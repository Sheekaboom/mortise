"""`mortise test`: run requirement files against CadQuery designs.

    mortise test [PATH ...]            # files (NAME.req.py) or folders (searched for *.req.py); default .
        --json                         # machine-readable, for scripts and AI agents
        --only R1,R4  --tag print  --variant 2
        --strict                       # unverified checks and unrecorded manual musts fail too
        --locked                       # fail if a requirement or its context changed since approval (CI)
        --approve [R1,R4]              # a person approves (all, or these); writes NAME.req.lock
        --record R9 "what I saw"       # a person records a manual check

    mortise score FILE.req.py --mutants mutants.toml   # how good are the requirements? (scoring.py)

    mortise cutlist DESIGN.py [--build build] [-p rack_units=6] [--kerf 1/8in] [--buy 2x4=8ft:4.98]
        [--optimize min_waste] [--format md|csv|plan-csv|json|svg] [-o FILE]
        # the cut list for the design's mortise.stock members; the design may set defaults in CUTLIST = {...}
        # exit 0, or 2 when a part can't be cut from the stock bought

    mortise instructions DESIGN.py [-o FILE.pdf|FILE.html] [--build build] [-p NAME=VALUE] [--auto]
        # step-by-step assembly pages; steps from the design's INSTRUCTIONS = {...} or worked out (--auto)
        # exit 0, or 2 when a step can't be assembled in that order

Exit codes (test): 0 every `must` passes in every variant; 2 one doesn't (or --locked/--strict says no);
1 the requirements file itself has an error.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import requirements as rq

MARK = {"pass": "pass", "fail": "FAIL", "unverified": "????", "manual": "todo", "recorded": "done", "skipped": "-"}


def _files(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for p in paths or ["."]:
        q = Path(p)
        if q.is_dir():
            out += sorted(x for x in q.rglob("*.req.py") if ".git" not in x.parts)
        else:
            out.append(q)
    return out


def _ids(s: str | None) -> set[str] | None:
    return {x.strip() for x in s.split(",") if x.strip()} if s else None


def test_file(path: Path, a) -> tuple[dict, int]:
    try:
        rf = rq.load(path)
    except Exception as e:  # noqa: BLE001
        # An error raised in another file (the design) is the design's fault: exit 2, not 1.
        import traceback
        origin = getattr(e, "filename", None) if isinstance(e, SyntaxError) else None
        if origin is None:
            tb = traceback.extract_tb(e.__traceback__)
            origin = tb[-1].filename if tb else None
        if origin and Path(origin).resolve() != path.resolve() and Path(origin).resolve().parent == path.resolve().parent:
            line = getattr(e, "lineno", None) if isinstance(e, SyntaxError) else traceback.extract_tb(e.__traceback__)[-1].lineno
            return {"file": str(path), "exit": 2,
                    "error": f"the design doesn't load: {type(e).__name__}: {getattr(e, 'msg', e)} "
                             f"({Path(origin).name}, line {line})"}, 2
        return {"file": str(path), "exit": 1, "error": rq._error_line(path.resolve(), e)}, 1
    only, tags = _ids(a.only), _ids(a.tag)
    known = {r.id for r in rf.requirements}
    for name, ids in (("--only", only), ("--approve", _ids(a.approve) if a.approve not in (None, "*") else None)):
        unknown = sorted((ids or set()) - known)
        if unknown:
            return {"file": str(path), "exit": 1, "error": f"{name}: no requirement {', '.join(unknown)} in {path.name}"}, 1
    if a.record and a.record[0] not in known:
        return {"file": str(path), "error": f"--record: no requirement {a.record[0]} in {path.name}"}, 1

    fps, ctx = rq.fingerprints(path)
    design = rq.design_fingerprint(path)
    lock = rq.read_lock(path)

    # A person approves, or records a manual check. Agents are told never to do either.
    if a.approve is not None:
        ids = known if a.approve == "*" else _ids(a.approve)
        for r in rf.requirements:
            if r.id in ids:
                lock["requirements"][r.id] = {"fingerprint": fps[r.id], "context": ctx, "text": r.text,
                                              "approved": rq.stamp()}
        for gone in set(lock["requirements"]) - known:
            del lock["requirements"][gone]
        rq.write_lock(path, lock)
    if a.record:
        rid, note = a.record
        req = next(r for r in rf.requirements if r.id == rid)
        if not isinstance(req.check, rq.Manual):
            return {"file": str(path), "error": f"--record: {rid} is checked automatically; only manual(...) checks are recorded"}, 1
        lock.setdefault("records", {})[rid] = {"note": note, "date": rq.stamp(), "requirement": fps[rid],
                                               "context": ctx, "design": design}
        rq.write_lock(path, lock)

    variants, results, errors = rq.run(rf, only, tags, a.variant)
    doc = {"file": str(path), "variants": [{"label": v.label, "params": v.params} if v else None for v in variants],
           "errors": errors, "requirements": []}
    code = 0
    stale = []
    for r in rf.requirements:
        if r.id not in results:
            continue
        row = results[r.id]
        rec = rq.recorded(r.id, fps, ctx, design, lock)
        if rec:
            row = [rq.Result("recorded", rec["note"]) if x.status == "manual" else x for x in row]
        appr = rq.approval(r.id, fps, ctx, lock)
        if appr != "approved":
            stale.append(f"{r.id} ({appr})")
        doc["requirements"].append({
            "id": r.id, "text": r.text, "why": r.why, "source": r.source, "priority": r.priority,
            "tags": list(r.tags), "line": r.line, "approval": appr,
            "results": [{"status": x.status, "message": x.message} for x in row]})
        if r.priority == "must":
            sts = {x.status for x in row}
            if "fail" in sts:
                code = 2
            if a.strict and sts & {"unverified", "manual"}:
                code = 2
    if lock["requirements"] and stale:
        doc["warnings"] = [f"changed since approval or not approved: {', '.join(stale)}; ask the person to "
                           f"re-approve (mortise test --approve), or revert"]
    if a.locked:
        missing = sorted(set(lock["requirements"]) - known)
        if not lock["requirements"]:
            doc.setdefault("warnings", []).append(f"--locked: {rq.lock_path(path).name} is missing; nothing is approved")
            code = 2
        elif stale or missing:
            doc.setdefault("warnings", []).append("--locked: " + ", ".join(stale + [f"{m} (removed)" for m in missing]))
            code = 2
    doc["exit"] = code
    return doc, code


def human(doc: dict) -> str:
    if "error" in doc:
        return f"{doc['file']}: error: {doc['error']}"
    vs = [v for v in doc["variants"] if v]
    lines = [f"{doc['file']}  ({len(vs)} variant{'s' if len(vs) != 1 else ''})"]
    for e in doc["errors"]:
        lines.append(f"  error: {e}")
    labels = [v["label"] if v else None for v in doc["variants"]]
    counts: dict[str, int] = {}
    for r in doc["requirements"]:
        sts = [x["status"] for x in r["results"] if x["status"] != "skipped"]
        worst = next((s for s in ("fail", "unverified", "manual", "recorded", "pass") if s in sts), "pass")
        counts[f"{r['priority']} {worst}"] = counts.get(f"{r['priority']} {worst}", 0) + 1
        flag = "" if r["approval"] == "approved" else f"  [{r['approval']}]"
        lines.append(f"  {r['id']:<5} {MARK[worst]:<4}  {r['text']}{'' if r['priority'] == 'must' else ' (should)'}{flag}")
        shown = set()
        for lab, x in zip(labels, r["results"]):
            if x["status"] in ("pass", "skipped") or not x["message"]:
                continue
            key = (x["status"], x["message"])
            if key in shown:
                continue
            shown.add(key)
            same = [l for l, y in zip(labels, r["results"]) if (y["status"], y["message"]) == key]
            where = "every variant" if len(same) == len([l for l in labels if l]) and len(same) > 1 else "; ".join(same)
            lines.append(f"          [{where}] {x['message']}")
    for w in doc.get("warnings", []):
        lines.append(f"  warning: {w}")
    summary = ", ".join(f"{v} {k}" for k, v in sorted(counts.items()))
    lines.append(f"  {summary}  →  exit {doc['exit']}")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="mortise")
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("test", help="run requirement files")
    t.add_argument("paths", nargs="*")
    t.add_argument("--json", action="store_true")
    t.add_argument("--only")
    t.add_argument("--tag")
    t.add_argument("--variant", type=int, help="run only this variant (1-based)")
    t.add_argument("--strict", action="store_true")
    t.add_argument("--locked", action="store_true")
    t.add_argument("--approve", nargs="?", const="*", default=None, metavar="IDS")
    t.add_argument("--record", nargs=2, metavar=("ID", "NOTE"))
    sc = sub.add_parser("score", help="score requirements against broken and harmless copies of the design")
    sc.add_argument("req")
    sc.add_argument("--mutants", required=True)
    sc.add_argument("--jobs", type=int, default=2)
    sc.add_argument("--json", action="store_true")
    cl = sub.add_parser("cutlist", help="cut list for a design built from mortise.stock members")
    cl.add_argument("design", help="the design's .py file")
    cl.add_argument("--build", default=None, help="function returning the members (default: build)")
    cl.add_argument("-p", "--param", action="append", default=[], metavar="NAME=VALUE")
    cl.add_argument("--kerf", help="blade width, e.g. 1/8in or 3mm (default 1/8in)")
    cl.add_argument("--buy", action="append", default=[], metavar="ID=LEN[,LEN][:PRICE]",
                    help="stock to buy, e.g. 2x4=8ft:4.98 or plywood_3/4=96inx48in:52 (repeatable)")
    cl.add_argument("--optimize", choices=["min_waste", "min_count", "min_cost", "none"])
    cl.add_argument("--min-offcut")
    cl.add_argument("--trim", help="squaring cut off each length before the first part")
    cl.add_argument("--units", choices=["in", "mm"])
    cl.add_argument("--title")
    cl.add_argument("--format", default="md", choices=["md", "csv", "plan-csv", "json", "svg"])
    cl.add_argument("-o", "--output", help="write here instead of printing")
    ins = sub.add_parser("instructions", help="step-by-step assembly instructions (PDF or HTML)")
    ins.add_argument("design", help="the design's .py file")
    ins.add_argument("-o", "--output", help="FILE.pdf or FILE.html (default: DESIGN-instructions.pdf)")
    ins.add_argument("--build", default=None, help="function returning the members (default: build)")
    ins.add_argument("-p", "--param", action="append", default=[], metavar="NAME=VALUE")
    ins.add_argument("--auto", action="store_true", help="work out the steps even if the design lists them")
    a = ap.parse_args(argv)
    if a.cmd == "instructions":
        return instructions_cmd(a)
    if a.cmd == "cutlist":
        return cutlist_cmd(a)
    if a.cmd == "score":
        from . import scoring
        res = scoring.score(Path(a.req), Path(a.mutants), a.jobs,
                            progress=(lambda *_: None) if a.json else (lambda m: print(m, flush=True)))
        print(json.dumps(res, indent=1) if a.json else "\n" + scoring.human(res))
        return 0
    if a.variant is not None:
        a.variant -= 1
    files = _files(a.paths)
    if not files:
        print("no *.req.py files found", file=sys.stderr)
        return 1
    docs, codes = [], []
    for f in files:
        d, c = test_file(f, a)
        docs.append(d)
        codes.append(c)
    # A broken requirements file (1) outranks a failing design (2): fix the file first.
    code = 1 if 1 in codes else max(codes)
    if a.json:
        print(json.dumps(docs if len(docs) > 1 else docs[0], indent=1))
    else:
        print("\n\n".join(human(d) for d in docs))
    return code


def _parse_buy(spec: str) -> list:
    from .stock import Stock, length
    if "=" not in spec:
        raise ValueError(f"--buy {spec!r}: use ID=LENGTH[,LENGTH][:PRICE], e.g. 2x4=8ft:4.98")
    id_, rest = spec.split("=", 1)
    price = None
    if ":" in rest:
        rest, pr = rest.rsplit(":", 1)
        price = float(pr)
    out = []
    for item in rest.split(","):
        if "x" in item.lower() and not item.lower().endswith("x"):
            x, y = item.lower().split("x", 1)
            out.append(Stock(id_, x=length(x), y=length(y), price=price))
        else:
            out.append(Stock(id_, length(item), price=price))
    return out


def _load_design(path: Path):
    import importlib.util
    path = path.resolve()
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location(path.stem.replace(".", "_"), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


def _build_design(a):
    """Load the design file and call its build function: (module, built, params) or an exit code."""
    import ast
    path = Path(a.design)
    try:
        mod = _load_design(path)
    except Exception as e:  # noqa: BLE001
        print(f"{path}: the design doesn't load: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    name = a.build or "build"
    fn = getattr(mod, name, None)
    if not callable(fn):
        fns = [k for k, v in vars(mod).items() if callable(v) and getattr(v, "__module__", None) == mod.__name__
               and not k.startswith("_")]
        print(f"{path}: no function `{name}`; use --build with one of: {', '.join(fns) or 'none'}", file=sys.stderr)
        return 1
    params = {}
    for p in a.param:
        k, _, v = p.partition("=")
        try:
            params[k] = ast.literal_eval(v)
        except (ValueError, SyntaxError):
            params[k] = v
    try:
        return mod, fn(**params), params
    except Exception as e:  # noqa: BLE001
        print(f"{path}: {name}() failed: {type(e).__name__}: {e}", file=sys.stderr)
        return 2


def instructions_cmd(a) -> int:
    from .instructions import make
    r = _build_design(a)
    if isinstance(r, int):
        return r
    mod, built, params = r
    cfg = dict(getattr(mod, "INSTRUCTIONS", {}) or {})
    if a.auto:
        cfg.pop("steps", None)
    opts = {k: v for k, v in (getattr(mod, "CUTLIST", {}) or {}).items() if k != "title"}
    out = a.output or f"{Path(a.design).stem}-instructions.pdf"
    if not out.endswith((".pdf", ".html")):
        print("error: -o must end in .pdf or .html", file=sys.stderr)
        return 1
    doc = make(built, cfg, cutlist_opts=opts)
    doc.save(out)
    print(f"{out}: {len(doc.steps)} steps, {len(doc.pages)} pages")
    for p in doc.problems:
        print(f"problem: {p}", file=sys.stderr)
    return 2 if doc.problems else 0


def cutlist_cmd(a) -> int:
    import ast
    from .stock import cutlist, length
    path = Path(a.design)
    try:
        mod = _load_design(path)
    except Exception as e:  # noqa: BLE001
        print(f"{path}: the design doesn't load: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    name = a.build or "build"
    fn = getattr(mod, name, None)
    if not callable(fn):
        fns = [k for k, v in vars(mod).items() if callable(v) and getattr(v, "__module__", None) == mod.__name__
               and not k.startswith("_")]
        print(f"{path}: no function `{name}`; use --build with one of: {', '.join(fns) or 'none'}", file=sys.stderr)
        return 1
    params = {}
    for p in a.param:
        k, _, v = p.partition("=")
        try:
            params[k] = ast.literal_eval(v)
        except (ValueError, SyntaxError):
            params[k] = v
    opts = dict(getattr(mod, "CUTLIST", {}) or {})
    try:
        if a.kerf:
            opts["kerf"] = length(a.kerf)
        if a.buy:
            opts["buy"] = [s for b in a.buy for s in _parse_buy(b)]
        if a.optimize:
            opts["optimize"] = a.optimize
        if a.min_offcut:
            opts["min_offcut"] = length(a.min_offcut)
        if a.trim:
            opts["trim"] = length(a.trim)
        if a.units:
            opts["units"] = a.units
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    opts.setdefault("title", a.title or (path.stem + (" (" + ", ".join(f"{k}={v!r}" for k, v in params.items()) + ")"
                                                      if params else "")))
    if a.title:
        opts["title"] = a.title
    try:
        built = fn(**params)
    except Exception as e:  # noqa: BLE001
        print(f"{path}: {name}() failed: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    cl = cutlist(built, **opts)
    text = {"md": cl.markdown, "csv": cl.csv, "plan-csv": cl.plan_csv, "json": cl.json, "svg": cl.svg}[a.format]()
    if a.output:
        Path(a.output).write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    for p in cl.problems:
        print(f"problem: {p}", file=sys.stderr)
    if not cl.pieces:
        print(f"{path}: {name}() returned no mortise.stock members (lumber/stock/panel)", file=sys.stderr)
    return 2 if cl.problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
