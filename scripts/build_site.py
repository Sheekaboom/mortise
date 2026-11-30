"""Build the workbench's static site into _site/ (spec/workbench.md WB-095, WB-096; LK-060, LK-061).

    python scripts/build_site.py [--out _site] [--no-npm]

Steps:
1. `npm ci` in web/ (exact versions; package-lock.json pins their hashes).
2. Pack the mortise Python package the browser needs (mortise/__init__.py and mortise/lite, without
   the native backend) into py/mortise-lite.zip.
3. Trim Pyodide's standard library to the files the Lite tier uses (scripts/lite_stdlib.mjs runs the
   engine through startup, the import allow-list and good and failing builds, and lists them).
4. Copy Pyodide's core, manifold-3d, the workbench page, the worker, and the example designs
   (with examples/index.json for the Examples menu).
5. Check: the trimmed engine builds the example under Node, with the same members as natively.
6. Report each file's brotli-compressed size; fail if the Lite tier's first visit is over 6 MB
   (WB-091). The report is written to _site/size-report.json.

Needs Node 18+ and npm. Run from anywhere; paths are relative to the repository.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
BUDGET = 6 * 1024 * 1024          # WB-091: Lite's first visit, compressed

PYODIDE_FILES = ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "pyodide-lock.json"]
MANIFOLD_FILES = ["manifold.js", "manifold.wasm"]
PAGES = ["index.html", "lite.mjs", "lite.worker.js", "lite-test.html"]
EXAMPLE = "examples/rack_cradle/rack_1u_cradle.py"
# the workbench's Examples menu, in order (the first opens on a first visit): name, main file, files
EXAMPLES = [
    {"name": "bracket.py", "main": "bracket.py", "files": ["examples/bracket/bracket.py"]},
    {"name": "rack_1u_cradle (with requirements)", "main": "rack_1u_cradle.py",
     "files": ["examples/rack_cradle/rack_1u_cradle.py", "examples/rack_cradle/rack_1u_cradle.req.py"]},
]


def run(cmd: list[str], **kw) -> str:
    print("+", " ".join(cmd), flush=True)
    return subprocess.run(cmd, check=True, text=True, capture_output=True, **kw).stdout


def pack_python(dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    src = ROOT / "src"
    # stored, not deflated: the server's brotli compresses plain text much better than deflated data
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_STORED) as z:
        z.write(src / "mortise" / "__init__.py", "mortise/__init__.py")
        for p in sorted((src / "mortise" / "lite").glob("*.py")):
            if p.name != "_backend_native.py":
                z.write(p, f"mortise/lite/{p.name}")
    return dest


def trim_stdlib(full: Path, keep: list[str], dest: Path) -> None:
    keep_set = set(keep)
    with zipfile.ZipFile(full) as src, zipfile.ZipFile(dest, "w", zipfile.ZIP_STORED) as out:
        names = set(src.namelist())
        missing = keep_set - names
        if missing:
            raise SystemExit(f"stdlib files not in Pyodide's zip: {sorted(missing)[:5]}")
        for info in src.infolist():
            if info.filename in keep_set:
                out.writestr(info, src.read(info.filename), compress_type=zipfile.ZIP_STORED)


def brotli_sizes(files: list[Path]) -> dict[str, int]:
    script = ("const fs=require('fs'),z=require('zlib');const out={};"
              "for(const f of process.argv.slice(1)){out[f]=z.brotliCompressSync(fs.readFileSync(f),"
              "{params:{[z.constants.BROTLI_PARAM_QUALITY]:11}}).length}console.log(JSON.stringify(out))")
    return json.loads(run(["node", "-e", script, *map(str, files)]))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ROOT / "_site"))
    ap.add_argument("--no-npm", action="store_true", help="use web/node_modules as it is")
    args = ap.parse_args(argv)
    out = Path(args.out).resolve()

    if not args.no_npm:
        run(["npm", "ci", "--no-audit", "--no-fund"], cwd=WEB)
    nm = WEB / "node_modules"
    if out.exists():
        shutil.rmtree(out)
    (out / "pyodide").mkdir(parents=True)
    (out / "manifold").mkdir()

    zip_path = pack_python(out / "py" / "mortise-lite.zip")

    keep = json.loads(run(["node", str(ROOT / "scripts" / "lite_stdlib.mjs"), str(WEB), str(zip_path),
                           str(ROOT / EXAMPLE), "rack_mount", '{"keystone": "right"}']).strip().splitlines()[-1])
    trim_stdlib(nm / "pyodide" / "python_stdlib.zip", keep, out / "pyodide" / "python_stdlib.zip")
    print(f"stdlib: kept {len(keep)} files")

    for f in PYODIDE_FILES:
        shutil.copy2(nm / "pyodide" / f, out / "pyodide" / f)
    for f in MANIFOLD_FILES:
        shutil.copy2(nm / "manifold-3d" / f, out / "manifold" / f)
    for f in PAGES:
        shutil.copy2(WEB / f, out / f)
    (out / "examples").mkdir()
    index = []
    for ex in EXAMPLES:
        for f in ex["files"]:
            shutil.copy2(ROOT / f, out / "examples" / Path(f).name)
        index.append({"name": ex["name"], "main": ex["main"], "files": [Path(f).name for f in ex["files"]]})
    (out / "examples" / "index.json").write_text(json.dumps(index, indent=1))

    # check the trimmed engine: same members as the native Lite kernel
    check = json.loads(run(["node", str(ROOT / "tests" / "web" / "lite_node.mjs"), str(WEB), str(zip_path),
                            str(ROOT / EXAMPLE), "rack_mount", '{"keystone": "right"}',
                            str(out / "pyodide" / "python_stdlib.zip")]).strip().splitlines()[-1])
    if check["diagnostics"] or not check["members"]:
        raise SystemExit(f"the trimmed engine failed to build the example: {check['diagnostics']}")
    print(f"check: built {len(check['members'])} members under Node in {check['ms']} ms")

    first_visit = [p for p in out.rglob("*") if p.is_file() and "examples" not in p.parts
                   and p.name != "size-report.json"]
    sizes = brotli_sizes(first_visit)
    rel = {str(Path(k).relative_to(out)): v for k, v in sizes.items()}
    total = sum(rel.values())
    report = {"budget_bytes": BUDGET, "first_visit_brotli_bytes": total, "files": dict(sorted(rel.items()))}
    (out / "size-report.json").write_text(json.dumps(report, indent=2))
    for name, n in sorted(rel.items(), key=lambda kv: -kv[1]):
        print(f"  {n / 1024:8.1f} KB  {name}")
    print(f"Lite first visit: {total / 1024 / 1024:.2f} MB compressed (budget {BUDGET / 1024 / 1024:.0f} MB)")
    if total > BUDGET:
        print("over the WB-091 budget", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
