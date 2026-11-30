// Which standard-library files the Lite tier uses (LK-061): start the engine, import the modules
// designs may use, run a build that succeeds, one that fails and one that hits an unsupported call,
// then print (JSON) the stdlib file of every module loaded.
//   node scripts/lite_stdlib.mjs WEB_DIR MORTISE_ZIP DESIGN_FILE ENTRY PARAMS_JSON
import {readFileSync} from 'node:fs';
import {basename, resolve} from 'node:path';

const [webDir, zipPath, designPath, entry, paramsJson] = process.argv.slice(2);
const web = resolve(webDir) + '/';
const {startLite} = await import(web + 'lite.mjs');
const lite = await startLite({
  pyodideURL: web + 'node_modules/pyodide/',
  manifoldURL: web + 'node_modules/manifold-3d/',
  mortiseZip: readFileSync(zipPath),
});
// the allow-list designs may import (spec/lite-kernel.md LK-061)
lite.pyodide.runPython(`
import math, itertools, functools, dataclasses, typing, enum, collections, json, re, random
import statistics, fractions, decimal`);
const design = {[basename(designPath)]: readFileSync(designPath, 'utf8')};
const builds = [
  [design, basename(designPath), entry, JSON.parse(paramsJson)],
  [{'bad.py': 'import cadquery as cq\ndef build():\n    return cq.Workplane().box(1, 1, 1).fillet(1)\n'}, 'bad.py', 'build', {}],
  [{'err.py': 'def build():\n    raise ValueError("x")\n'}, 'err.py', 'build', {}],
  [{'syn.py': 'def build(:\n'}, 'syn.py', 'build', {}],
];
for (const [files, main, e, params] of builds) lite.build({files, main, entry: e, params});
const files = lite.pyodide.runPython(`
import sys, json
stdlib = [p for p in sys.path if p.startswith('/lib/python') and not p.endswith('site-packages')]
out = set()
for name, mod in list(sys.modules.items()):
    origin = getattr(getattr(mod, '__spec__', None), 'origin', None) or getattr(mod, '__file__', None)
    if not origin:
        continue
    for root in stdlib:
        if origin.startswith(root + '/'):
            out.add(origin[len(root) + 1:])
json.dumps(sorted(out))`);
console.log(files);
