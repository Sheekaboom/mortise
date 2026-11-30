"""`mortise score`: how good are these requirements? Mutation testing.

    mortise score FILE.req.py --mutants mutants.toml [--jobs 2] [--json]

The mutant file lists copies of the design, each one change away from it:

    design = "shelf.py"                 # relative to the mutant file

    [[mutant]]
    id = "lip_too_low"
    defect = true                       # a broken copy the requirements should reject
    concern = "retention"               # fit, assembly, retention, service, manufacture, use, variants
    what = "The lip is 2 mm tall"
    [[mutant.edit]]
    old = "LIP_H = 12.0"
    new = "LIP_H = 2.0"

Rejected = a `must` fails or is unverified. A copy whose design doesn't build tells you nothing
about the requirements: it's reported as a bad label, not a catch.

Score = catch rate × (1 − false-reject rate), and 0 if the requirements reject the design itself.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def _run(req: Path, design_name: str, design_text: str) -> dict:
    with tempfile.TemporaryDirectory(prefix="mortise-score-") as td:
        d = Path(td)
        for f in req.parent.iterdir():
            if f.is_file() and f.suffix in (".py", ".step", ".stl", ".lock") or f.name.endswith(".req.lock"):
                shutil.copy(f, d / f.name)
        (d / design_name).write_text(design_text, encoding="utf-8")
        p = subprocess.run([sys.executable, "-m", "mortise.cli", "test", str(d / req.name), "--json"],
                           capture_output=True, text=True, cwd=d)
        try:
            doc = json.loads(p.stdout)
        except json.JSONDecodeError:
            return {"error": (p.stderr or p.stdout)[-500:], "failed": [], "built": False}
    if "error" in doc:
        return {"error": doc["error"], "failed": [], "built": True}
    failed = []
    for r in doc["requirements"]:
        if r["priority"] != "must":
            continue
        if any(x["status"] in ("fail", "unverified") for x in r["results"]):
            failed.append(r["id"])
    return {"failed": failed, "built": not doc["errors"], "errors": doc["errors"],
            "messages": {r["id"]: [x["message"] for x in r["results"] if x["status"] in ("fail", "unverified")]
                         for r in doc["requirements"] if r["id"] in failed}}


def score(req: Path, mutants: Path, jobs: int = 2, progress=print) -> dict:
    spec = tomllib.loads(mutants.read_text(encoding="utf-8"))
    design = (mutants.parent / spec["design"]).resolve()
    base = design.read_text(encoding="utf-8")
    cases = [{"id": "reference", "defect": False, "concern": "", "edit": []}] + spec["mutant"]

    def one(m):
        text = base
        for e in m.get("edit", []):
            n = text.count(e["old"])
            if n != 1:
                return {**m, "result": {"error": f"edit target found {n} times: {e['old'][:60]!r}", "failed": [], "built": False}}
            text = text.replace(e["old"], e["new"])
        r = _run(req.resolve(), design.name, text)
        progress(f"{m['id']:28} {'defect' if m.get('defect', True) else 'ok    '} "
                 f"{'rejected by ' + ','.join(r['failed']) if r['failed'] else ('ERROR ' + r['error'][:80] if r.get('error') else 'accepted')}")
        return {**m, "result": r}

    with ThreadPoolExecutor(jobs) as ex:
        res = list(ex.map(one, cases))
    ref, rest = res[0], res[1:]
    defects = [m for m in rest if m.get("defect", True) and m["result"].get("built") and not m["result"].get("error")]
    goods = [m for m in rest if not m.get("defect", True) and m["result"].get("built") and not m["result"].get("error")]
    bad = [m["id"] for m in rest if not m["result"].get("built") or m["result"].get("error")]
    caught = [m for m in defects if m["result"]["failed"]]
    wrongly = [m for m in goods if m["result"]["failed"]]
    catch = len(caught) / len(defects) if defects else 0.0
    fr = len(wrongly) / len(goods) if goods else 0.0
    ref_rejected = bool(ref["result"]["failed"]) or bool(ref["result"].get("error"))
    by_concern: dict[str, list[int]] = {}
    for m in defects:
        c = by_concern.setdefault(m.get("concern") or "other", [0, 0])
        c[1] += 1
        c[0] += bool(m["result"]["failed"])
    per_req: dict[str, dict] = {}
    for m in caught:
        for rid in m["result"]["failed"]:
            e = per_req.setdefault(rid, {"catches": 0, "only": 0})
            e["catches"] += 1
            if len(m["result"]["failed"]) == 1:
                e["only"] += 1
    return {
        "score": 0.0 if ref_rejected else round(catch * (1 - fr), 3),
        "reference_rejected": ref_rejected, "reference": ref["result"],
        "caught": f"{len(caught)}/{len(defects)}", "wrongly_rejected": f"{len(wrongly)}/{len(goods)}",
        "by_concern": {k: f"{a}/{b}" for k, (a, b) in sorted(by_concern.items())},
        "per_requirement": dict(sorted(per_req.items(), key=lambda kv: int(kv[0][1:]) if kv[0][1:].isdigit() else 0)),
        "missed": [{"id": m["id"], "what": m.get("what", "")} for m in defects if not m["result"]["failed"]],
        "wrongly_rejected_ids": [{"id": m["id"], "by": m["result"]["failed"]} for m in wrongly],
        "bad_labels": bad,
    }


def human(s: dict) -> str:
    lines = [f"score {s['score']}  (caught {s['caught']} broken copies; wrongly rejected {s['wrongly_rejected']} good ones)"]
    if s["reference_rejected"]:
        lines.append(f"  the design itself is rejected: {s['reference']}")
    lines.append("  by concern: " + ", ".join(f"{k} {v}" for k, v in s["by_concern"].items()))
    lines.append("  per requirement (catches / only catcher): " +
                 ", ".join(f"{k} {v['catches']}/{v['only']}" for k, v in s["per_requirement"].items()))
    for m in s["missed"]:
        lines.append(f"  missed: {m['id']}: {m['what']}")
    for m in s["wrongly_rejected_ids"]:
        lines.append(f"  wrongly rejected: {m['id']} by {', '.join(m['by'])}")
    for b in s["bad_labels"]:
        lines.append(f"  bad label (doesn't build or edit doesn't apply): {b}")
    return "\n".join(lines)
