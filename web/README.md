# The mortise workbench (web)

The browser workbench of `spec/workbench.md`: code beside a live 3D view, built in the page.

| File | What it is |
|---|---|
| `index.html` | The workbench page. Copied from Tenon's viewer (`viewer/index.html` in Sheekaboom/tenon, Apache-2.0) and adapted for CadQuery: Python editing and highlighting, the Lite tier, parameters and variants, examples as workspaces (feature 001 task T05). |
| `lite.worker.js` | The Lite tier's Web Worker: Pyodide + manifold-3d + `mortise.lite`. Builds off the page's main thread. |
| `lite.mjs` | The Lite engine, shared by the worker and `tests/web/lite_node.mjs` (Node). |
| `lite-test.html` | A bare page that builds the rack cradle with the worker (used by `tests/web/test_browser.py`). |
| `package.json`, `package-lock.json` | Pinned Pyodide and manifold-3d (exact versions and hashes). |

Build and try it:

```sh
python scripts/build_site.py                 # writes _site/ (npm ci, trimmed stdlib, size budget)
python -m http.server -d _site 8000          # then open http://localhost:8000/
python -m pytest -q tests/web                # headless Chromium against _site/ (needs `pip install playwright`)
```

The page builds with the Lite tier: a mesh preview within 0.02 mm of CadQuery. Calls Lite can't
build show as "needs Full" diagnostics. The Full tier (real OpenCascade), requirements, export,
`mortise serve` and the assistant come in later tasks (`spec/features/001-web-workbench/tasks.md`).
