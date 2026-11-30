// The Lite tier's engine (spec/workbench.md WB-001, WB-010; spec/lite-kernel.md LK-060):
// Pyodide + manifold-3d + the mortise.lite Python package, with a `build` function.
// Used by lite.worker.js in the browser and by tests/web/lite_node.mjs under Node.

/**
 * Start the engine.
 * @param {object} o
 * @param {string} o.pyodideURL   folder (URL or path, ending in /) with pyodide.mjs, pyodide.asm.*, pyodide-lock.json
 * @param {string} [o.stdlibURL]  the (trimmed) python_stdlib.zip; default: the one in pyodideURL
 * @param {string} o.manifoldURL  folder with manifold.js and manifold.wasm
 * @param {ArrayBuffer|Uint8Array} o.mortiseZip  the mortise Python package (mortise/__init__.py, mortise/lite/...)
 * @param {(stage: string) => void} [o.onProgress]
 */
export async function startLite({pyodideURL, stdlibURL, manifoldURL, mortiseZip, onProgress = () => {}}) {
  onProgress('loading Python');
  const [{loadPyodide}, {default: ManifoldModule}] = await Promise.all([
    import(pyodideURL + 'pyodide.mjs'),
    import(manifoldURL + 'manifold.js'),
  ]);
  const [pyodide, manifold] = await Promise.all([
    loadPyodide({indexURL: pyodideURL, ...(stdlibURL ? {stdLibURL: stdlibURL} : {}), packages: []}),
    ManifoldModule({locateFile: (f) => manifoldURL + f}).then((m) => { m.setup(); return m; }),
  ]);
  onProgress('loading the Lite kernel');
  pyodide.registerJsModule('_manifold', manifold);
  const zipBytes = mortiseZip instanceof ArrayBuffer ? new Uint8Array(mortiseZip)
    : new Uint8Array(mortiseZip.buffer, mortiseZip.byteOffset, mortiseZip.byteLength);   // also a Node Buffer
  pyodide.unpackArchive(zipBytes, 'zip', {extractDir: '/lib/mortise'});
  pyodide.runPython("import sys\nsys.path.insert(0, '/lib/mortise')");
  const runner = pyodide.pyimport('mortise.lite._runner');
  onProgress('ready');

  return {
    pyodide,
    /**
     * Build a workspace's design (WB-010 `build`).
     * @param {{files: Object<string,string>, main: string, entry?: string|null, params?: object}} req
     * @returns {{tier: 'lite', exact: false, members: Array, diagnostics: Array, ms: number}}
     */
    build({files, main, entry, params = {}}) {
      const pyFiles = pyodide.toPy(files);
      const pyParams = pyodide.toPy(params || {});
      try {
        // no entry: the runner finds it (`build`, else the function the requirements name, ...);
        // `undefined` reaches Python as None (JavaScript's null would arrive as JsNull)
        const r = runner.build(pyFiles, main, entry == null ? undefined : entry, pyParams);
        try {
          return r.toJs({dict_converter: Object.fromEntries});
        } finally {
          r.destroy();
        }
      } finally {
        pyFiles.destroy();
        pyParams.destroy();
      }
    },
  };
}

/** The buffers in a build result, to transfer (not copy) from the worker (WB-012). */
export function transferables(result) {
  return result.members.flatMap((m) => [m.positions.buffer, m.indices.buffer, m.faces.buffer]);
}
