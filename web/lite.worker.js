// The Lite tier's Web Worker (spec/workbench.md WB-001, WB-006, WB-010).
// Messages in:  {id, type: 'build', files, main, entry?, params?}
// Messages out: {type: 'progress', stage} | {id, type: 'result', result} | {id, type: 'error', message}
// Mesh buffers in results are transferred, not copied (WB-012).
import {startLite, transferables} from './lite.mjs';

const here = new URL('./', self.location);
let engine = null;

function start() {
  if (!engine) {
    engine = (async () => {
      const zip = await (await fetch(new URL('py/mortise-lite.zip', here))).arrayBuffer();
      return startLite({
        pyodideURL: new URL('pyodide/', here).href,
        stdlibURL: new URL('pyodide/python_stdlib.zip', here).href,
        manifoldURL: new URL('manifold/', here).href,
        mortiseZip: zip,
        onProgress: (stage) => self.postMessage({type: 'progress', stage}),
      });
    })();
  }
  return engine;
}

self.onmessage = async (ev) => {
  const msg = ev.data || {};
  try {
    const lite = await start();
    if (msg.type === 'build') {
      const result = lite.build(msg);
      self.postMessage({id: msg.id, type: 'result', result}, transferables(result));
    } else if (msg.type === 'start') {
      self.postMessage({id: msg.id, type: 'result', result: {ready: true}});
    } else {
      throw new Error(`Unknown message type: ${msg.type}`);
    }
  } catch (e) {
    self.postMessage({id: msg.id, type: 'error', message: String(e && e.message || e)});
  }
};

start();
