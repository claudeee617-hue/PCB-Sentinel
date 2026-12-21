"""Network-exposure hardening for the local-first API.

PCB Sentinel is meant to run on the user's own machine. Anything that reaches the API can
upload archives, start CPU-heavy jobs (ngspice, kicad-cli) and apply repairs on the working
copy, so the server must never be reachable by strangers without a credential.

Rules implemented here:
* Binding to a non-loopback address is refused unless an API token is configured
  (or the operator explicitly opts out, e.g. inside a container whose port is published
  on 127.0.0.1 only).
* When a token is configured, every ``/api`` call except ``/api/health`` needs
  ``Authorization: Bearer <token>``.
* Without a token (loopback mode) the ``Host`` header must be a local name (blocks DNS
  rebinding) and state-changing requests must be same-origin (blocks cross-site POSTs).
* Expensive endpoints (import, job creation) have an hourly cap, and imports are refused
  once the data directory passes a size quota.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import os
import re
import threading
import time
from collections import deque
from urllib.parse import urlsplit

MIN_TOKEN_LENGTH = 16
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "testserver"}

ENV_TOKEN = "PCB_SENTINEL_API_TOKEN"
ENV_ALLOWED_HOSTS = "PCB_SENTINEL_ALLOWED_HOSTS"
ENV_ALLOW_INSECURE_BIND = "PCB_SENTINEL_ALLOW_INSECURE_BIND"


def get_api_token() -> str:
    return os.environ.get(ENV_TOKEN, "").strip()


def token_problem(token: str) -> str:
    """Return why a configured token is unusable, or an empty string."""
    if token and len(token) < MIN_TOKEN_LENGTH:
        return f"{ENV_TOKEN} must be at least {MIN_TOKEN_LENGTH} characters."
    return ""


def is_loopback_host(host: str) -> bool:
    h = (host or "").strip().strip("[]").lower()
    if h == "localhost":
        return True
    try:
        return ipaddress.ip_address(h).is_loopback
    except ValueError:
        return False


def bind_refusal(host: str) -> str:
    """Return the refusal message when binding ``host`` would expose an unprotected API."""
    if is_loopback_host(host):
        return ""
    token = get_api_token()
    bad = token_problem(token)
    if bad:
        return bad
    if token:
        return ""
    if os.environ.get(ENV_ALLOW_INSECURE_BIND) == "1":
        return ""
    return (
        f"Refusing to listen on {host!r}: the API has no login, so anyone who can reach it could "
        f"upload files and run jobs on this machine. Use --host 127.0.0.1, or set {ENV_TOKEN} "
        f"(16+ characters) to require a bearer token. Container images that publish the port on "
        f"127.0.0.1 only can set {ENV_ALLOW_INSECURE_BIND}=1."
    )


def _allowed_hostnames() -> set[str]:
    out = set(LOCAL_HOSTS)
    raw = os.environ.get(ENV_ALLOWED_HOSTS, "")
    out.update(h.strip().strip("[]").lower() for h in raw.split(",") if h.strip())
    return out


def _hostname(host_header: str) -> str:
    try:
        return (urlsplit("//" + host_header).hostname or "").lower()
    except ValueError:
        return ""


def check_request(method: str, path: str, headers, allowed_origins: list[str]) -> tuple[int, str] | None:
    """Return (status, detail) when the request must be refused, otherwise None.

    ``headers`` is any case-insensitive mapping (Starlette ``Headers``).
    """
    if not path.startswith("/api"):
        return None  # static dashboard files carry no data
    if path == "/api/health":
        return None
    method = method.upper()
    token = get_api_token()
    if token:
        if method == "OPTIONS":
            return None  # CORS preflight carries no credentials
        auth = headers.get("authorization", "")
        supplied = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        if not supplied or not hmac.compare_digest(supplied.encode(), token.encode()):
            return 401, "Missing or invalid API token."
        return None
    # Loopback mode: no credential, so defend against browsers acting for another website.
    host_header = headers.get("host", "")
    if _hostname(host_header) not in _allowed_hostnames():
        return 403, f"Host not allowed. Set {ENV_ALLOWED_HOSTS} or configure {ENV_TOKEN}."
    if method not in SAFE_METHODS:
        origin = headers.get("origin")
        if origin:
            same_origin = urlsplit(origin).netloc.lower() == host_header.lower()
            if not same_origin and origin not in allowed_origins:
                return 403, "Cross-origin request refused."
        elif headers.get("sec-fetch-site", "").lower() == "cross-site":
            return 403, "Cross-site request refused."
    return None


class HourlyLimit:
    """Thread-safe sliding-window counter (global, not per client)."""

    def __init__(self, env_name: str, default: int, window_s: float = 3600.0):
        try:
            self.limit = int(os.environ.get(env_name, default))
        except ValueError:
            self.limit = default
        self.window = window_s
        self._hits: deque[float] = deque()
        self._lock = threading.Lock()

    def take(self) -> float:
        """Record one use. Returns 0 if allowed, otherwise seconds until a slot frees up."""
        if self.limit <= 0:
            return 0.0
        now = time.monotonic()
        with self._lock:
            while self._hits and now - self._hits[0] >= self.window:
                self._hits.popleft()
            if len(self._hits) >= self.limit:
                return max(1.0, self.window - (now - self._hits[0]))
            self._hits.append(now)
        return 0.0


def dir_size_bytes(root) -> int:
    total = 0
    for dirpath, _dirs, files in os.walk(root):
        for fn in files:
            try:
                total += os.lstat(os.path.join(dirpath, fn)).st_size
            except OSError:
                continue
    return total


class LeaseLimit:
    """Caps concurrent long-lived requests (SSE streams): a global cap and a per-key cap.

    Every lease carries an expiry so that a lease whose release never ran (client vanished before
    the response generator started) cannot hold a slot forever.
    """

    def __init__(self, env_total: str, default_total: int, env_per_key: str, default_per_key: int, ttl_s: float):
        def _int(name: str, default: int) -> int:
            try:
                return max(1, int(os.environ.get(name, default)))
            except ValueError:
                return default
        self.total = _int(env_total, default_total)
        self.per_key = _int(env_per_key, default_per_key)
        self.ttl = ttl_s
        self._leases: dict[int, tuple[str, float]] = {}
        self._next = 0
        self._lock = threading.Lock()

    def _reap(self, now: float) -> None:
        for token in [t for t, (_k, exp) in self._leases.items() if exp <= now]:
            del self._leases[token]

    def acquire(self, key: str) -> int | None:
        now = time.monotonic()
        with self._lock:
            self._reap(now)
            if len(self._leases) >= self.total:
                return None
            if sum(1 for k, _e in self._leases.values() if k == key) >= self.per_key:
                return None
            self._next += 1
            self._leases[self._next] = (key, now + self.ttl)
            return self._next

    def release(self, token: int) -> None:
        with self._lock:
            self._leases.pop(token, None)

    def active(self) -> int:
        with self._lock:
            self._reap(time.monotonic())
            return len(self._leases)


# ---------- browser hardening headers ----------

_INLINE_SCRIPT = re.compile(r"<script(?![^>]*\bsrc\s*=)[^>]*>(.*?)</script>", re.S | re.I)


def build_security_headers(index_html: str | None = None) -> dict[str, str]:
    """Headers added to every response.

    The dashboard is same-origin only (no CDN, fonts or analytics), so the policy allows nothing else.
    The few inline <script> blocks of the built index.html are allowed by hash instead of 'unsafe-inline'.
    """
    hashes = []
    for m in _INLINE_SCRIPT.finditer(index_html or ""):
        digest = base64.b64encode(hashlib.sha256(m.group(1).encode("utf-8")).digest()).decode()
        hashes.append(f"'sha256-{digest}'")
    csp = "; ".join([
        "default-src 'self'",
        "script-src " + " ".join(["'self'"] + hashes),
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data: blob:",
        "font-src 'self' data:",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ])
    return {
        "Content-Security-Policy": csp,
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
        "Cross-Origin-Opener-Policy": "same-origin",
    }
