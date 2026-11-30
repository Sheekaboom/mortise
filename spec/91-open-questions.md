# Open questions

Each entry: the question, why it matters, options, and the spec text it blocks. Answered questions move to the spec, an ADR or a feature plan, and are marked here with the answer.

**Q1 Where the UI code comes from.** Tenon's `viewer/index.html` is one 4,000-line file with its own WebGL renderer, layouts and panels (TOOL-044..047, TOOL-053). Options: (a) copy it and replace the Tenon-specific parts (scene format, diagnostics, operations, Requirements panel); (b) extract the language-neutral parts (renderer, layouts, workspace, panels) into a package both projects use; (c) start again. Proposal: (a) now, (b) if Tenon keeps changing. Blocks feature 001 T03.

**Q2 Which devices are "capable" of Full** (WB-004). `navigator.deviceMemory` is only in Chromium browsers and rounds down. Options: memory ≥ 4 GB; a timed trial load; always ask. Blocks WB-004's final wording.

**Q3 Calling manifold from Pyodide** (LK-060). Options: (a) the JavaScript `manifold-3d` package through Pyodide's `js` bridge, with a thin adapter so the same kernel also runs on the native `manifold3d` Python package for the parity suite; (b) a Pyodide build of the `manifold3d` Python package, if one exists or can be built small, which removes the adapter. Proposal: (a), revisit after a size check of (b).

**Q4 Lite's checks: port or rewrite?** (LK-050). Tenon's mesh judge is Rust. Options: port the needed parts to Python over manifold (one language with mortise, slower); compile Tenon's `verify`/`print3d` mesh code to wasm and call it (fast, but couples mortise to Tenon's Rust crates). Proposal: Python port of the fit and motion checks first, measure, then decide for printing checks.

**Q5 Preview STL from Lite.** WB-070 keeps all exports in Full and Native. Should Lite allow an STL of its mesh, marked "preview", for a quick test print? It is mesh-accurate to 0.02 mm, but would be printed without exact checks. Proposal: no for v1.

**Q6 The assistant in Lite without a server** (WB-084). A key typed into a static page and sent from the browser needs the provider's browser-access header (Anthropic's `anthropic-dangerous-direct-browser-access`), and exposes the key to any script on the page. Options: allow it with the warning and WB-096's no-third-party-scripts rule; require Native for the assistant; offer a hosted proxy later. Proposal: allow it with the warning.

**Q7 Which Full wheel.** Upstream OCP.wasm (`cadquery-ocp-novtk-OCP.wasm`, 23.7 MB) or the CadQuery-only build (yawkat/ocp-wasm-cadquery, 17.9 MB, lazy bindings, ~6 s load). The second is smaller and faster but a single maintainer's fork. Proposal: the CadQuery-only build, pinned by hash, with upstream as the fallback, after checking that the 25 OCP modules mortise imports (`BRep`, `BRepAlgoAPI`, `BRepExtrema`, `BRepPrimAPI`, `IntCurvesFace`, `GCPnts`, … in `src/mortise/*.py`) are among its 139.
