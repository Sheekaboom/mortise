"""Running a workspace's design in the Lite kernel: the `build` message of the workbench (WB-010).

The browser worker (web/lite.mjs) calls `build(...)`; it also runs natively, which is how the tests
check it. A workspace is a set of files with paths relative to one root (WB-011); imports between
them resolve against the workspace only.

    build(files={"shelf.py": "..."}, main="shelf.py", entry="build", params={"width": 300})
    -> {"tier": "lite", "exact": False, "members": [...], "diagnostics": [...], "ms": 12.3}

Each member: name, positions (array of float32, x y z per vertex), indices (uint32, three per
triangle), faces (uint32, the face index of each triangle, for selection), volume, bbox
[xmin, ymin, zmin, xmax, ymax, zmax]. Each diagnostic: kind ("error" or "lite-unsupported"), message,
file and line in the workspace (when known), and for lite-unsupported the call (WB-013).
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import time
import traceback
import types
from array import array
from pathlib import Path

from . import Shape, Workplane, activate
from ._unsupported import LiteUnsupported

_ROOT = Path("/workspace") if sys.platform == "emscripten" else Path(tempfile.gettempdir()) / "mortise-lite-workspace"


class _NotInLite:
    """LK-061: the browser's Python has a trimmed standard library. Importing a module that was left
    out says so (this finder runs only after the normal ones found nothing)."""

    def find_spec(self, fullname, path=None, target=None):
        top = fullname.partition(".")[0]
        if top in sys.stdlib_module_names:
            raise ModuleNotFoundError(
                f"`{fullname}` isn't in the Lite tier's Python (its standard library is trimmed to keep the "
                f"page small): Build with Full", name=fullname)
        return None


if sys.platform == "emscripten" and not any(isinstance(f, _NotInLite) for f in sys.meta_path):  # pragma: no cover
    sys.meta_path.append(_NotInLite())


def _write_workspace(files: dict[str, str]) -> Path:
    root = _ROOT
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    for rel, text in files.items():
        p = (root / rel).resolve()
        if root.resolve() not in p.parents:
            raise ValueError(f"Workspace path leaves the workspace: {rel}")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return root


def _forget_workspace_modules(root: Path) -> None:
    prefix = str(root)
    for name, mod in list(sys.modules.items()):
        f = getattr(mod, "__file__", None)
        if f and str(f).startswith(prefix):
            del sys.modules[name]


def _members(result, prefix: str = "") -> list[tuple[str, Shape]]:
    if isinstance(result, dict):
        out = []
        for k, v in result.items():
            out += _members(v, f"{prefix}.{k}" if prefix else str(k))
        return out
    if isinstance(result, (list, tuple)):
        out = []
        for i, v in enumerate(result):
            out += _members(v, f"{prefix}[{i}]")
        return out
    if isinstance(result, Workplane):
        shapes = [v for v in result.vals() if isinstance(v, Shape)]
        if not shapes:
            return []
        if len(shapes) == 1:
            return [(prefix or "result", shapes[0])]
        return [(f"{prefix}[{i}]", s) for i, s in enumerate(shapes)]
    if isinstance(result, Shape):
        return [(prefix or "result", result)]
    return []


def _mesh_member(name: str, shape: Shape) -> dict:
    topo = shape._topology()
    pos = array("f", [c for v in topo.verts for c in v])
    idx = array("I", [i for t in topo.tris for i in t])
    faces = array("I", topo.tri_face)
    bb = shape.BoundingBox()
    return {"name": name, "positions": pos, "indices": idx, "faces": faces, "volume": shape.Volume(),
            "bbox": [bb.xmin, bb.ymin, bb.zmin, bb.xmax, bb.ymax, bb.zmax], "face_count": len(topo.faces)}


def _diagnostic(exc: BaseException, root: Path) -> dict:
    d: dict = {"kind": "error", "type": type(exc).__name__, "message": str(exc) or type(exc).__name__}
    if isinstance(exc, LiteUnsupported):
        d.update(kind="lite-unsupported", call=exc.call)
        if exc.filename and str(Path(exc.filename).resolve()).startswith(str(root.resolve())):
            d.update(file=str(Path(exc.filename).resolve().relative_to(root.resolve())), line=exc.line)
        return d
    if isinstance(exc, SyntaxError) and exc.filename:
        try:
            d.update(file=str(Path(exc.filename).resolve().relative_to(root.resolve())), line=exc.lineno,
                     column=exc.offset)
        except ValueError:
            pass
        return d
    for frame in reversed(traceback.extract_tb(exc.__traceback__)):    # deepest frame in the workspace
        try:
            rel = Path(frame.filename).resolve().relative_to(root.resolve())
        except ValueError:
            continue
        d.update(file=str(rel), line=frame.lineno)
        break
    return d


def build(files: dict[str, str], main: str, entry: str = "build", params: dict | None = None) -> dict:
    t0 = time.perf_counter()
    out: dict = {"tier": "lite", "exact": False, "members": [], "diagnostics": []}
    root = _ROOT
    try:
        root = _write_workspace(dict(files))
        _forget_workspace_modules(root)
        sys.path.insert(0, str(root))
        with activate():
            path = root / main
            name = Path(main).with_suffix("").as_posix().replace("/", ".")
            mod = types.ModuleType(name)
            mod.__file__ = str(path)
            sys.modules[name] = mod
            exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), mod.__dict__)
            fn = getattr(mod, entry, None)
            if not callable(fn):
                raise NameError(f"{main} has no function `{entry}(**params)` to build")
            result = fn(**dict(params or {}))
            for member_name, shape in _members(result):
                out["members"].append(_mesh_member(member_name, shape))
    except BaseException as e:  # noqa: BLE001 - every failure becomes a diagnostic
        if isinstance(e, (KeyboardInterrupt, SystemExit)):
            raise
        out["diagnostics"].append(_diagnostic(e, root))
    finally:
        if sys.path and sys.path[0] == str(root):
            sys.path.pop(0)
    out["ms"] = round((time.perf_counter() - t0) * 1000, 1)
    return out
