"""LK-030: recording the operations a Lite build runs, for the workbench's operation overlays (WB-035).

While `recording(root)` is active, each supported Workplane call that creates or changes a solid
adds one entry per thing it made (one per stack point for solids and holes, one per profile for
extrude, one per shape for moves) in the format of Tenon's scene `ops` (TOOL-046): kind, source
span, bounding boxes before and after, and the kind's own values. Values are in the entry's frame:
world coordinates when the call ran, except solids, whose outline is in the solid's own placement
(so a rotated box shows as a rotated box).

Every Shape carries its *lineage*: for each recorded entry that contributed to it, the matrices
that take the entry's frame to the shape's coordinates now. Later moves compose into them, booleans
merge them, so when the build returns, each member's lineage says which entries it shows and where
(`uses`). An entry that no member carries has `uses: []` ("not part of the model shown").

Only the outermost recorded call counts: a call made by another Workplane method (mirror's union,
say) is part of that method's entry. Limits as Tenon TOOL-046i: 4096 entries per build and 64 uses
per entry; the rest are counted.
"""
from __future__ import annotations

import ast
import functools
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Optional

from ._geom import BoundBox, Matrix

MAX_OPS = 4096
MAX_USES = 64

_I = Matrix()


class Recorder:
    def __init__(self, root: Path):
        self.root = str(Path(root).resolve())
        self.ops: list[dict] = []
        self.dropped = 0
        self.depth = 0
        self.span: Optional[dict] = None
        self._calls: dict[str, dict] = {}       # file -> {(end line, end col, method): start}
        self._texts: dict[str, list[str]] = {}
        self._positions: dict = {}              # code object -> its instructions' positions

    # ---- where the call is ------------------------------------------------------------------

    def _caller(self) -> Optional[tuple[str, Any]]:
        """The deepest frame in the workspace's files: (relative path, frame)."""
        f = sys._getframe(2)
        prefix = self.root.rstrip("/") + "/"
        while f is not None:
            fn = f.f_code.co_filename
            if fn.startswith(prefix):
                return fn[len(prefix):], f
            f = f.f_back
        return None

    def _source(self, filename: str):
        """The file's lines, and where each method call's name starts, by where the call ends."""
        if filename not in self._texts:
            try:
                text = Path(filename).read_text(encoding="utf-8")
            except OSError:
                text = ""
            self._texts[filename] = text.splitlines()
            calls: dict = {}
            try:
                for node in ast.walk(ast.parse(text)):
                    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                            and node.func.end_lineno is not None):
                        calls[(node.end_lineno, node.end_col_offset, node.func.attr)] = (
                            node.func.end_lineno, node.func.end_col_offset - len(node.func.attr))
            except SyntaxError:
                pass
            self._calls[filename] = calls
        return self._texts[filename], self._calls[filename]

    def span_of(self, method: str) -> Optional[dict]:
        found = self._caller()
        if found is None:
            return None
        rel, frame = found
        code = frame.f_code
        try:
            positions = self._positions.get(code)
            if positions is None:
                positions = self._positions[code] = list(code.co_positions())
            line, end_line, col, end_col = positions[frame.f_lasti // 2]
        except (IndexError, ValueError, AttributeError):
            line, end_line, col, end_col = frame.f_lineno, None, None, None
        lines, calls = self._source(code.co_filename)
        if line is None:
            line = frame.f_lineno
        start, end = (line, col), (end_line, end_col)
        # A method call's span starts at the method's name, so each call in a chain has its own
        # span (TOOL-046b): find the Call that ends where this one does and calls `method`.
        start = calls.get((end_line, end_col, method), start)

        def chars(ln: int, byte_col: Optional[int]) -> int:   # UTF-8 byte offset -> 1-based column
            if byte_col is None or not (1 <= ln <= len(lines)):
                return 1
            return len(lines[ln - 1].encode("utf-8")[:byte_col].decode("utf-8", "replace")) + 1

        span = {"file": rel, "start": [start[0], chars(*start)]}
        if end[0] is not None:
            span["end"] = [end[0], chars(*end) - 1 if end[1] else 1]
        return span

    # ---- entries ------------------------------------------------------------------------------

    def add(self, kind: str, fields: dict) -> Optional[int]:
        if len(self.ops) >= MAX_OPS:
            self.dropped += 1
            return None
        entry = {"kind": kind, "span": self.span, "before": None, "after": None}
        entry.update(fields)
        entry["uses"] = []
        self.ops.append(entry)
        return len(self.ops) - 1

    def uses(self, members: Iterable[tuple[str, Any]]) -> None:
        """Fill each entry's `uses` from the members' lineages."""
        dropped: dict[int, int] = {}
        for name, shape in members:
            for idx, (mats, extra) in getattr(shape, "_lin", {}).items():
                entry = self.ops[idx]
                for m in mats:
                    if len(entry["uses"]) < MAX_USES:
                        entry["uses"].append({"node": name, "m": [_r(x) for row in m.m for x in row]})
                    else:
                        dropped[idx] = dropped.get(idx, 0) + 1
                if extra:
                    dropped[idx] = dropped.get(idx, 0) + extra
        for idx, n in dropped.items():
            self.ops[idx]["uses_dropped"] = n


_REC: Optional[Recorder] = None


@contextmanager
def recording(root: Path):
    global _REC
    prev, _REC = _REC, Recorder(root)
    try:
        yield _REC
    finally:
        _REC = prev


def active() -> bool:
    return _REC is not None and _REC.depth == 1 and _REC.span is not None


def operation(method):
    """Mark a Workplane method whose solids are recorded; only the outermost such call records."""
    name = method.__name__

    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        rec = _REC
        if rec is None:
            return method(self, *args, **kwargs)
        rec.depth += 1
        try:
            if rec.depth == 1:
                rec.span = rec.span_of(name)
            return method(self, *args, **kwargs)
        finally:
            rec.depth -= 1
            if rec.depth == 0:
                rec.span = None
    return wrapper


def note(kind: str, shapes, frame: Matrix = _I, **fields) -> None:
    """Record one entry made by the current call, and mark `shapes` (its results) as showing it."""
    if not active():
        return
    idx = _REC.add(kind, {k: _clean(v) for k, v in fields.items()})
    if idx is None:
        return
    for s in shapes if isinstance(shapes, (list, tuple)) else [shapes]:
        s._lin = merge(s._lin, {idx: ((frame,), 0)})


# ---- lineage -----------------------------------------------------------------------------------
# A lineage maps an entry's index to (matrices, uses dropped). Lineages are never changed in place.

def _key(m: Matrix):
    return tuple(round(x, 6) for row in m.m for x in row)


def merge(*lins: dict) -> dict:
    lins = [x for x in lins if x]
    if not lins:
        return {}
    if len(lins) == 1:
        return lins[0]
    out: dict = {}
    for lin in lins:
        for idx, (mats, extra) in lin.items():
            if idx not in out:
                out[idx] = (mats, extra)
                continue
            have, n = out[idx]
            seen = {_key(m) for m in have}
            add = [m for m in mats if _key(m) not in seen]
            room = MAX_USES - len(have)
            out[idx] = (have + tuple(add[:max(room, 0)]), n + extra + max(len(add) - max(room, 0), 0))
    return out


def transform(lin: dict, m: Matrix) -> dict:
    if not lin:
        return lin
    return {idx: (tuple(m * x for x in mats), extra) for idx, (mats, extra) in lin.items()}


# ---- values ------------------------------------------------------------------------------------

def _r(x: float) -> float:
    x = round(float(x), 4)
    return 0.0 if x == 0 else x


def box(bb: Optional[BoundBox]) -> Optional[dict]:
    if bb is None or bb.xmin > bb.xmax:
        return None
    return {"min": [_r(bb.xmin), _r(bb.ymin), _r(bb.zmin)], "max": [_r(bb.xmax), _r(bb.ymax), _r(bb.zmax)]}


def _clean(v):
    if isinstance(v, BoundBox):
        return box(v)
    if hasattr(v, "toTuple"):
        return [_r(x) for x in v.toTuple()]
    if isinstance(v, float):
        return _r(v)
    if isinstance(v, (list, tuple)):
        return [_clean(x) for x in v]
    return v
