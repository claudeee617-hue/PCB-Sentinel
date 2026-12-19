"""S-expression parser for KiCad files. Keeps the source line of each list node."""
from __future__ import annotations


class Node(list):
    """A list that also records the source line where it started."""

    __slots__ = ("line",)

    def __init__(self, *args, line: int | None = None):
        super().__init__(*args)
        self.line = line


class SExprError(ValueError):
    pass


def parse_sexpr(text: str, keep_lines: bool = True) -> Node:
    """Parse one S-expression document into nested Node/list objects."""
    stack: list[Node] = []
    root: Node | None = None
    line = 1
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c == "\n":
            line += 1
            i += 1
        elif c in " \t\r":
            i += 1
        elif c == "(":
            if not stack and root is not None:
                raise SExprError(f"unexpected second top-level expression at line {line}")
            node = Node(line=line if keep_lines else None)
            if stack:
                stack[-1].append(node)
            else:
                root = node
            stack.append(node)
            i += 1
        elif c == ")":
            if not stack:
                raise SExprError(f"unexpected ')' at line {line}")
            stack.pop()
            i += 1
        elif c == '"':
            j = i + 1
            buf = []
            while j < n:
                ch = text[j]
                if ch == "\\" and j + 1 < n:
                    nxt = text[j + 1]
                    buf.append({"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\"}.get(nxt, nxt))
                    j += 2
                    continue
                if ch == '"':
                    break
                if ch == "\n":
                    line += 1
                buf.append(ch)
                j += 1
            if j >= n:
                raise SExprError(f"unterminated string at line {line}")
            tok = "".join(buf)
            if stack:
                stack[-1].append(tok)
            i = j + 1
        else:
            j = i
            while j < n and text[j] not in ' \t\r\n()"':
                j += 1
            tok = text[i:j]
            if stack:
                stack[-1].append(tok)
            i = j
    if stack:
        raise SExprError("unexpected end of file: unclosed '('")
    if root is None:
        raise SExprError("empty S-expression document")
    return root


def find(node, key: str):
    """Return the first child list whose head is key."""
    for child in node:
        if isinstance(child, list) and child and child[0] == key:
            return child
    return None


def find_all(node, key: str) -> list:
    return [c for c in node if isinstance(c, list) and c and c[0] == key]


def atom(node, key: str, index: int = 1, default=None):
    child = find(node, key)
    if child is None or len(child) <= index:
        return default
    return child[index]


def fnum(val, default: float = 0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def unquote(val: str) -> str:
    return val
