"""`mortise test`: run requirement files against CadQuery designs.

    mortise test [PATH ...]            # files (NAME.req.py) or folders (searched for *.req.py); default .
        --json                         # machine-readable, for scripts and AI agents
        --only R1,R4  --tag print  --variant 2
        --strict                       # unverified checks and unrecorded manual musts fail too
        --locked                       # fail if a requirement or its context changed since approval (CI)
        --approve [R1,R4]              # a person approves (all, or these); writes NAME.req.lock
        --record R9 "what I saw"       # a person records a manual check

    mortise score FILE.req.py --mutants mutants.toml   # how good are the requirements? (scoring.py)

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
    a = ap.parse_args(argv)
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


if __name__ == "__main__":
    raise SystemExit(main())
