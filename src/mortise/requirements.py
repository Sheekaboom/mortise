"""Requirement files: `require(...)`, `subject(...)`, `manual(...)`, and running them.

A requirement file is a Python file named `NAME.req.py` next to the design:

    from mortise import require, subject, manual, insertable, retained, Y
    import shelf                                    # the design, a module beside this file

    shelf_ = subject(shelf.build, variants=[{"width": w} for w in (300, 450)])

    require("R1", lambda m: insertable(m.router, into=[m.board, m.lip], frm=Y),
            text="The router slides in from the back")
    require("R2", manual("Hang it on the studs and pull down hard"),
            text="Holds 10 kg on the wall", why="Router plus cables, with margin")

Each requirement's check is a function of one variant of the design, `m`, whose attributes are
the members the design returns (`m.router`), and whose `m.params` are that variant's parameters.
It returns something truthy when the requirement is met: a `Check` (it says why), a bool, or a
comparison of a measurement. `manual("how")` marks a check a person does and records.
"""
from __future__ import annotations

import ast
import hashlib
import json
import runpy
import sys
import traceback
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Callable

from .checks import Check
from .geom import Part, occ

# The file being loaded registers into this.
_current: "RequirementFile | None" = None


@dataclass
class Manual:
    how: str


def manual(how: str) -> Manual:
    """A check a person does: `require("R9", manual("Pull it hard"), text=…)`."""
    return Manual(how)


@dataclass
class Requirement:
    id: str
    check: Callable[[Any], Any] | Manual
    text: str
    why: str | None = None
    source: str | None = None
    priority: str = "must"
    tags: tuple[str, ...] = ()
    line: int = 0


@dataclass
class Subject:
    build: Callable[..., dict]
    variants: list[dict]


class Variant:
    """One configuration of the design: `m.<member>` for its members, `m.params` for its parameters."""

    def __init__(self, params: dict, members: dict, raw: dict | None = None):
        self.params = dict(params)
        self._members = members
        self.raw = raw if raw is not None else {}   # what build() returned, e.g. for stock.cutlist(m)

    def __getattr__(self, name: str):
        members = self.__dict__.get("_members", {})
        if name in members:
            return members[name]
        raise AttributeError(f"the design has no member `{name}` (it has: {', '.join(members) or 'none'})")

    def __getitem__(self, name: str):
        return self.__getattr__(name)

    @property
    def members(self) -> dict:
        return dict(self._members)

    @property
    def label(self) -> str:
        return ", ".join(f"{k}={v!r}" for k, v in self.params.items()) or "default"


def _as_member(name: str, v):
    if isinstance(v, (list, tuple)):
        return [_as_member(f"{name}[{i}]", x) for i, x in enumerate(v)]
    if v is None:
        return None
    return v if isinstance(v, Part) else Part(name, occ(v))


@dataclass
class RequirementFile:
    path: Path
    requirements: list[Requirement] = field(default_factory=list)
    subject: Subject | None = None


def require(id: str, check, *, text: str, why: str | None = None, source: str | None = None,
            priority: str = "must", tags=()) -> None:
    """Declare a requirement. `check` is a function of a variant (`lambda m: …`) or `manual(...)`."""
    if _current is None:
        raise RuntimeError("require() is only meaningful in a requirements file run by `mortise test`")
    if not text or not str(text).strip():
        raise ValueError(f"{id}: every requirement needs text=…, one plain sentence a person can approve")
    if priority not in ("must", "should"):
        raise ValueError(f"{id}: priority is \"must\" or \"should\"")
    if any(r.id == id for r in _current.requirements):
        raise ValueError(f"{id} is declared twice")
    if not (callable(check) or isinstance(check, Manual)):
        raise TypeError(f"{id}: the check must be a function of the design (lambda m: …) or manual(\"…\")")
    line = sys._getframe(1).f_lineno
    _current.requirements.append(Requirement(id, check, text, why, source, priority, tuple(tags), line))


def subject(build: Callable[..., dict], variants: list[dict] | None = None):
    """Declare the design under test: `build(**params)` returns its members, as a dict.

    `variants` lists every configuration you'll build; each requirement runs once per variant.
    """
    if _current is None:
        raise RuntimeError("subject() is only meaningful in a requirements file run by `mortise test`")
    if _current.subject is not None:
        raise ValueError("a requirements file has one subject; use one file per design")
    _current.subject = Subject(build, list(variants) if variants else [{}])
    return _current.subject


def load(path: Path) -> RequirementFile:
    """Run a requirements file and collect what it declares."""
    global _current
    rf = RequirementFile(path.resolve())
    _current = rf
    folder = str(path.resolve().parent)
    # Load the design fresh: forget any module named like a file in this folder (an earlier run,
    # or another folder's design of the same name, may have imported one).
    for f in Path(folder).glob("*.py"):
        sys.modules.pop(f.stem, None)
    for name, mod in list(sys.modules.items()):
        mf = getattr(mod, "__file__", None)
        if mf and str(Path(mf).resolve().parent) == folder:
            del sys.modules[name]
    sys.path.insert(0, folder)
    try:
        runpy.run_path(str(path), run_name="__mortise_requirements__")
    finally:
        _current = None
        if sys.path and sys.path[0] == folder:
            sys.path.pop(0)
    if rf.subject is None and rf.requirements:
        raise ValueError(f"{path.name} has requirements but no subject(...): say which design they test")
    return rf


# ---------------------------------------------------------------- fingerprints and the lock file

def _require_calls(tree: ast.Module) -> dict[str, ast.stmt]:
    out = {}
    for st in tree.body:
        if (isinstance(st, ast.Expr) and isinstance(st.value, ast.Call)
                and getattr(st.value.func, "id", getattr(st.value.func, "attr", None)) == "require"
                and st.value.args and isinstance(st.value.args[0], ast.Constant)):
            out[str(st.value.args[0].value)] = st
    return out


def fingerprints(path: Path) -> tuple[dict[str, str], str]:
    """Per-requirement fingerprints (its whole `require(...)` call) and the context fingerprint
    (everything else in the file: imports, fixtures, the subject, helpers)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    calls = _require_calls(tree)
    h = lambda node: hashlib.sha256(ast.dump(node, include_attributes=False).encode()).hexdigest()[:16]  # noqa: E731
    reqs = {k: h(v) for k, v in calls.items()}
    rest = ast.Module(body=[st for st in tree.body if st not in calls.values()], type_ignores=[])
    return reqs, h(rest)


def design_fingerprint(path: Path) -> str:
    """The design's source: every other .py file beside the requirements file."""
    hs = hashlib.sha256()
    for f in sorted(path.resolve().parent.glob("*.py")):
        if f.name.endswith(".req.py") or f.name.startswith("test_"):
            continue
        hs.update(f.name.encode())
        hs.update(f.read_bytes())
    return hs.hexdigest()[:16]


def lock_path(path: Path) -> Path:
    return path.with_name(path.name[: -len(".req.py")] + ".req.lock") if path.name.endswith(".req.py") \
        else path.with_suffix(".lock")


def read_lock(path: Path) -> dict:
    lp = lock_path(path)
    if lp.exists():
        return json.loads(lp.read_text(encoding="utf-8"))
    return {"version": 1, "requirements": {}, "records": {}}


def write_lock(path: Path, lock: dict) -> None:
    lock_path(path).write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def approval(rid: str, fps: dict, ctx: str, lock: dict) -> str:
    e = lock["requirements"].get(rid)
    if e is None:
        return "new"
    return "approved" if e.get("fingerprint") == fps.get(rid) and e.get("context") == ctx else "changed"


def recorded(rid: str, fps: dict, ctx: str, design: str, lock: dict) -> dict | None:
    r = lock.get("records", {}).get(rid)
    if r and r.get("requirement") == fps.get(rid) and r.get("context") == ctx and r.get("design") == design:
        return r
    return None


# ---------------------------------------------------------------- running

@dataclass
class Result:
    status: str          # pass | fail | unverified | manual | recorded
    message: str = ""


def _status(value) -> Result:
    if isinstance(value, Check):
        return Result("pass" if value.ok else "fail", value.message)
    if isinstance(value, Manual):
        return Result("manual", value.how)
    if isinstance(value, bool) or type(value).__name__ == "bool_":
        return Result("pass" if bool(value) else "fail", "" if value else "the check is false")
    if isinstance(value, (int, float)):
        return Result("unverified", f"the check gave a number ({float(value):g}), not True/False: compare it, "
                                    f"e.g. `play(...) >= 0.05`")
    return Result("unverified", f"a check must give True/False, not {type(value).__name__}")


def _error_line(path: Path, e: BaseException) -> str:
    frames = [f for f in traceback.extract_tb(e.__traceback__)]
    mine = [f for f in frames if Path(f.filename).resolve() == path]
    where = f" (line {mine[-1].lineno})" if mine else ""
    return f"{type(e).__name__}: {e}{where}"


def run(rf: RequirementFile, only: set[str] | None = None, tags: set[str] | None = None,
        variant: int | None = None) -> tuple[list[Variant | None], dict[str, list[Result]], list[str]]:
    """Evaluate every requirement for every variant. Returns (variants, results by id, errors)."""
    errors: list[str] = []
    assert rf.subject is not None
    variants: list[Variant | None] = []
    for i, params in enumerate(rf.subject.variants):
        if variant is not None and i != variant:
            variants.append(None)
            continue
        try:
            built = rf.subject.build(**params)
            if not isinstance(built, dict):
                raise TypeError(f"the design must return a dict of members, not {type(built).__name__}")
            members = {k: _as_member(k, v) for k, v in built.items()}
            variants.append(Variant(params, members, built))
        except Exception as e:  # noqa: BLE001 - report any design failure
            errors.append(f"variant {i + 1} ({params}): the design doesn't build: {_error_line(rf.path, e)}")
            variants.append(Variant(params, {}))
            variants[-1].__dict__["_error"] = _error_line(rf.path, e)
    results: dict[str, list[Result]] = {}
    for r in rf.requirements:
        if only and r.id not in only:
            continue
        if tags and not (tags & set(r.tags)):
            continue
        row = []
        for v in variants:
            if v is None:
                row.append(Result("skipped"))
                continue
            if isinstance(r.check, Manual):
                row.append(Result("manual", r.check.how))
                continue
            if "_error" in v.__dict__:
                row.append(Result("fail", "the design doesn't build: " + v.__dict__["_error"]))
                continue
            try:
                row.append(_status(r.check(v)))
            except Exception as e:  # noqa: BLE001 - a broken requirement is unverified, never a pass
                row.append(Result("unverified", _error_line(rf.path, e)))
        results[r.id] = row
    return variants, results, errors


def stamp() -> str:
    return date.today().isoformat()
