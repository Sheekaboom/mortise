// Run the browser's Lite engine (web/lite.mjs) under Node: the same Pyodide, manifold-3d and Python
// code as the browser, without a browser. Prints a JSON summary of one build.
//   node tests/web/lite_node.mjs WEB_DIR MORTISE_ZIP DESIGN_FILE ENTRY PARAMS_JSON [STDLIB_ZIP]
import {readFileSync} from 'node:fs';
import {basename, resolve} from 'node:path';

const [webDir, zipPath, designPath, entry, paramsJson, stdlib] = process.argv.slice(2);
const web = resolve(webDir) + '/';
const {startLite} = await import(web + 'lite.mjs');
const t0 = performance.now();
const lite = await startLite({
  pyodideURL: web + 'node_modules/pyodide/',
  manifoldURL: web + 'node_modules/manifold-3d/',
  ...(stdlib ? {stdlibURL: resolve(stdlib)} : {}),
  mortiseZip: readFileSync(zipPath),
});
const startMs = performance.now() - t0;
const files = {[basename(designPath)]: readFileSync(designPath, 'utf8')};
const r = lite.build({files, main: basename(designPath), entry, params: JSON.parse(paramsJson)});
const t1 = performance.now();
const r2 = lite.build({files, main: basename(designPath), entry, params: JSON.parse(paramsJson)});
const rebuildMs = performance.now() - t1;
const types = r.members.map((m) => [m.positions.constructor.name, m.indices.constructor.name, m.faces.constructor.name]);
const modules = lite.pyodide.runPython(
  "import sys\nsorted(n for n, m in sys.modules.items() if (getattr(m, '__file__', '') or '').startswith('/lib/python'))").toJs();
console.log(JSON.stringify({
  startMs, rebuildMs, ms: r.ms, diagnostics: r.diagnostics, types,
  members: r.members.map((m) => ({name: m.name, volume: m.volume, bbox: m.bbox, face_count: m.face_count,
                                  vertices: m.positions.length / 3, triangles: m.indices.length / 3,
                                  max_face: Math.max(...m.faces)})),
  second: r2.members.map((m) => m.volume),
  stdlib_modules: modules,
}));
