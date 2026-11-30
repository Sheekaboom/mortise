"""Running a workspace's design in the Lite kernel: the `build` message of the workbench (WB-010).

The browser worker (web/lite.mjs) calls `build(...)`; it also runs natively, which is how the tests
check it. A workspace is a set of files with paths relative to one root (WB-011); imports between
them resolve against the workspace only.

    build(files={"shelf.py": "..."}, main="shelf.py", entry="build", params={"width": 300})
    -> {"tier": "lite", "exact": False, "members": [...], "diagnostics": [...], "ms": 12.3}

Each member: name, positions (array of float32, x y z per vertex), indices (uint32, three per
triangle), faces (uint32, the face index of each triangle, for selection), volume, bbox
[xmin, ymin, zmin, xmax, ymax, zmax]. `ops`: the operations the build ran, for the workbench's
overlays (LK-030, WB-035; format in _ops.py), with `ops_dropped` past the limit. Each diagnostic: kind ("error" or "lite-unsupported"), message,
file and line in the workspace (when known), and for lite-unsupported the call (WB-013).
"""
from __future__ import annotations

import ast
import shutil
import sys
import tempfile
import time
import traceback
import types
from array import array
from pathlib import Path

from . import Shape, Workplane, _ops, activate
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


def _files_used(root: Path, main: str) -> list[str]:
    """The workspace files this build ran: the main file and every workspace module it imported."""
    used = {main}
    base = root.resolve()
    for mod in list(sys.modules.values()):
        f = getattr(mod, "__file__", None)
        if not f:
            continue
        try:
            used.add(Path(f).resolve().relative_to(base).as_posix())
        except ValueError:
            continue
    return sorted(used)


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


_SAFE_BUILTINS = {"range": range, "dict": dict, "list": list, "tuple": tuple, "str": str, "int": int,
                  "float": float, "bool": bool, "zip": zip, "enumerate": enumerate, "True": True,
                  "False": False, "None": None}


def _literal(node):
    try:
        return True, ast.literal_eval(node)
    except (ValueError, SyntaxError, TypeError):
        return False, None


def _requirement_subjects(files: dict[str, str], main: str):
    """(entry name, variants) from each *.req.py's `subject(design.fn, variants=[...])` naming `main`."""
    module = Path(main).with_suffix("").name
    for path, text in files.items():
        if not path.endswith(".req.py"):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        aliases = {module}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    if a.name == module:
                        aliases.add(a.asname or a.name)
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and getattr(node.func, "id", None) == "subject" and node.args):
                continue
            fn = node.args[0]
            if not (isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) and fn.value.id in aliases):
                continue
            variants = []
            for kw in node.keywords:
                if kw.arg == "variants":
                    try:   # a literal, or a comprehension over literals; no names, no calls but builtins
                        value = eval(compile(ast.Expression(kw.value), path, "eval"), {"__builtins__": _SAFE_BUILTINS})
                        variants = [dict(v) for v in value if isinstance(v, dict)]
                    except Exception:  # noqa: BLE001 - not evaluable without running the file
                        variants = []
            yield path, fn.attr, variants


def describe(files: dict[str, str], main: str) -> dict:
    """What the page needs before building, read from the source without running it (WB-030, WB-031):

    - entry: `build` if the main file defines it; else the function a requirements file's subject()
      names; else the last top-level public function whose parameters (at least one) all have
      defaults; else the last public function with no parameters;
    - params: the entry's keyword parameters with literal defaults (name, default, type);
    - variants: the variant presets the requirements files test, each with a label;
    - requirements: the requirements files that test this design.
    """
    files = dict(files)
    out: dict = {"entry": None, "params": [], "variants": [], "requirements": []}
    try:
        tree = ast.parse(files.get(main, ""))
    except SyntaxError:
        return out
    fns = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    subjects = list(_requirement_subjects(files, main))
    out["requirements"] = sorted({p for p, _, _ in subjects})

    def callable_bare(fn):        # public, no *args/**kwargs, every parameter has a default
        a = fn.args
        return (not fn.name.startswith("_") and not a.vararg and not a.kwarg and not a.posonlyargs
                and len(a.defaults) == len(a.args) and all(d is not None for d in a.kw_defaults))

    def n_params(fn):
        return len(fn.args.args) + len(fn.args.kwonlyargs)

    entry = "build" if "build" in fns else next((name for _, name, _ in subjects if name in fns), None)
    if entry is None:     # the last function with parameters, all defaulted; else the last one with none
        bare = [n for n, f in fns.items() if callable_bare(f)]
        with_params = [n for n in bare if n_params(fns[n])]
        entry = (with_params or bare or [None])[-1]
    out["entry"] = entry
    if entry is None:
        return out
    fn = fns[entry]
    pairs = list(zip(fn.args.args[len(fn.args.args) - len(fn.args.defaults):], fn.args.defaults))
    pairs += [(a, d) for a, d in zip(fn.args.kwonlyargs, fn.args.kw_defaults) if d is not None]
    for arg, default in pairs:
        ok, value = _literal(default)
        if not ok:
            continue
        kind = ("bool" if isinstance(value, bool) else "number" if isinstance(value, (int, float))
                else "text" if isinstance(value, str) else "none" if value is None else "other")
        out["params"].append({"name": arg.arg, "default": value, "type": kind,
                              "int": isinstance(value, int) and not isinstance(value, bool)})
    names = {p["name"] for p in out["params"]}
    for _, name, variants in subjects:
        if name != entry:
            continue
        for v in variants:
            label = ", ".join(f"{k}={v[k]!r}" for k in v)
            out["variants"].append({"label": label, "params": {k: x for k, x in v.items() if k in names}})
    # options for a text parameter: the values the variants use
    for p in out["params"]:
        if p["type"] == "text":
            opts = [v["params"][p["name"]] for v in out["variants"] if isinstance(v["params"].get(p["name"]), str)]
            if opts:
                p["options"] = list(dict.fromkeys([p["default"], *opts]))
    return out


def build(files: dict[str, str], main: str, entry: str | None = "build", params: dict | None = None) -> dict:
    t0 = time.perf_counter()
    files = dict(files)
    info = describe(files, main)
    if entry is None:
        entry = info["entry"] or "build"
    out: dict = {"tier": "lite", "exact": False, "members": [], "diagnostics": [], "ops": [], "ops_dropped": 0,
                 "entry": entry, "files_used": [main],
                 "params": info["params"], "variants": info["variants"], "requirements": info["requirements"]}
    root = _ROOT
    try:
        root = _write_workspace(files)
        _forget_workspace_modules(root)
        sys.path.insert(0, str(root))
        with activate(), _ops.recording(root) as rec:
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
            members = _members(result)
            for member_name, shape in members:
                out["members"].append(_mesh_member(member_name, shape))
            rec.uses(members)
            out["ops"], out["ops_dropped"] = rec.ops, rec.dropped
            out["files_used"] = _files_used(root, main)
    except BaseException as e:  # noqa: BLE001 - every failure becomes a diagnostic
        if isinstance(e, (KeyboardInterrupt, SystemExit)):
            raise
        out["diagnostics"].append(_diagnostic(e, root))
    finally:
        if sys.path and sys.path[0] == str(root):
            sys.path.pop(0)
    out["ms"] = round((time.perf_counter() - t0) * 1000, 1)
    return out
