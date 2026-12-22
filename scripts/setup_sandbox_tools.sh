#!/bin/bash
# One-command tool setup for a fresh Ubuntu 24.04 sandbox (root, apt access to archive.ubuntu.com).
#   - ngspice 42 from the normal archive
#   - KiCad 9.0.3 (needed for native ERC/DRC; Ubuntu 24.04 only ships 7.0, which has no `pcb drc`/`sch erc`)
#     unpacked into an isolated root at /opt/kc9 from Ubuntu 25.10 packages, so the system is not modified.
# Afterwards:  export PCB_SENTINEL_KICAD_CLI=/usr/local/bin/kicad-cli-9
# Takes a few minutes (about 180 MB download). The sandbox is not persistent, so rerun it in each new chat.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq && apt-get install -y -qq --no-install-recommends ngspice

Q=/opt/qapt; R=/opt/kc9

# The kicad-cli-9 wrapper bind-mounts /tmp, /home, /mnt, /proc and /dev inside $R. Deleting $R while they
# are still mounted would delete the real files, so unmount everything first and stop if anything remains.
mounts_under() {
  # mountinfo field 5 is the mount point; deepest paths first
  awk -v p="$1/" 'index($5, p) == 1 { print $5 }' /proc/self/mountinfo | sort -r
}
unmount_under() {
  [ -r /proc/self/mountinfo ] || { echo "ERROR: cannot read the mount table; refusing to delete $1" >&2; return 1; }
  dir=$(realpath -m "$1")
  mounts_under "$dir" | while IFS= read -r m; do
    mount --make-rprivate "$m" 2>/dev/null || true   # never propagate the unmount back to the source
    umount "$m" || true
  done
  if [ -n "$(mounts_under "$dir")" ]; then
    echo "ERROR: still mounted under $1; refusing to delete it:" >&2; mounts_under "$dir" >&2; return 1
  fi
}
unmount_under "$R"
rm -rf --one-file-system "$Q" "$R"; mkdir -p "$Q/state/lists/partial" "$Q/cache/archives/partial" "$R"; : > "$Q/status"
echo "deb [signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] http://archive.ubuntu.com/ubuntu questing main universe" > "$Q/sources.list"
cat > "$Q/apt.conf" <<CONF
Dir::State "$Q/state"; Dir::State::status "$Q/status"; Dir::Cache "$Q/cache";
Dir::Etc::sourcelist "$Q/sources.list"; Dir::Etc::sourceparts "/dev/null";
APT::Architecture "amd64"; APT::Get::Assume-Yes "true"; Acquire::Languages "none";
CONF
APT_CONFIG="$Q/apt.conf" apt-get update -qq
APT_CONFIG="$Q/apt.conf" apt-get install -d -y -qq --no-install-recommends kicad
for d in "$Q"/cache/archives/*.deb; do dpkg -x "$d" "$R" 2>/dev/null; done

cat > /usr/local/bin/kicad-cli-9 <<'WRAP'
#!/bin/sh
# Mounts are per sandbox call, so (re)mount on every run. Use absolute paths for input/output files.
# Root can chroot directly. Normal users use an unprivileged user+mount namespace
# (unshare -Urm), so chroot works on CI runners without sudo.
set -eu
R=/opt/kc9
# Relative paths do not resolve inside the chroot (it starts at /), so make file arguments absolute first.
n=$#; prev=""
while [ "$n" -gt 0 ]; do
  a=$1; shift; orig=$a
  case "$prev" in
    -o|--output) a=$(realpath -m -- "$a") ;;
    *) case "$a" in
         --output=*) a="--output=$(realpath -m -- "${a#--output=}")" ;;
         /*|-*) ;;
         *.*|*/*) if [ -e "$a" ]; then a=$(realpath -- "$a"); fi ;;
       esac ;;
  esac
  set -- "$@" "$a"; prev=$orig; n=$((n-1))
done
if [ "$(id -u)" -eq 0 ]; then
  for m in /tmp /home /mnt /proc /dev; do
    mountpoint -q "$R$m" 2>/dev/null || {
      mkdir -p "$R$m"
      if [ "$m" = /proc ]; then mount -t proc proc "$R/proc"; else mount --bind "$m" "$R$m"; fi
    }
  done
  export HOME=/tmp/kicad9home; mkdir -p "$HOME"
  exec chroot "$R" /usr/bin/kicad-cli "$@"
fi
if command -v unshare >/dev/null 2>&1 && unshare -Ur true >/dev/null 2>&1; then
  mkdir -p /tmp/kicad9home
  exec unshare -Urm sh -c '
    set -eu
    R=$1; shift
    for m in /tmp /home /mnt; do
      mkdir -p "$R$m"
      if [ -d "$m" ]; then mount --bind "$m" "$R$m"; fi
    done
    mkdir -p "$R/proc" "$R/dev"
    mount -t proc proc "$R/proc"
    mount --bind /dev "$R/dev" 2>/dev/null || true
    export HOME=/tmp/kicad9home
    exec chroot "$R" /usr/bin/kicad-cli "$@"
  ' sh "$R" "$@"
fi
echo "BLOCKED: kicad-cli-9 needs unprivileged user namespaces (unshare -Ur) or root for chroot." >&2
exit 126
WRAP
chmod 755 /usr/local/bin/kicad-cli-9
/usr/local/bin/kicad-cli-9 version
echo "ngspice: $(ngspice --version 2>&1 | grep -m1 ngspice-)"
echo "Now: export PCB_SENTINEL_KICAD_CLI=/usr/local/bin/kicad-cli-9"
