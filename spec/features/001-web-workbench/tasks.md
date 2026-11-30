# Tasks: Feature 001, web workbench

Each task is one PR, in order unless a dependency says otherwise. "Proves" names the tests the PR adds or turns green.

## W1: Lite tier and the page

- [x] T01 **Lite kernel core:** mesh adapter (native `manifold3d`), `Workplane` stack, named planes (LK-011), `box`, `cylinder`, `sphere`, `rect`/`circle`/`polygon`/`polyline` + `extrude`, `translate`/`rotate`/`mirror`, booleans, `BoundingBox`/`Volume`, `LiteUnsupported` (LK-003) — *proves:* parity harness (LK-040) and the first ~30 cases, run against real CadQuery in CI.
- [x] T02 **Faces and selectors:** face IDs through booleans (LK-013), `faces`/`edges`/`vertices` selectors, `workplane()` on a face with CadQuery's origin rules, `tag`, `hole`/`cboreHole`/`cskHole`, `pushPoints`/`rarray`/`polarArray`, `cutBlind`/`cutThruAll`, `revolve`, `slot2D`, `wedge` — *proves:* parity cases for every LK-001 row; depends on T01.
- [x] T03 **The example in Lite:** the rack cradle builds for all variants within tolerance; mutants report (LK-041) — *proves:* `tests/parity/test_example.py`; depends on T02.
- [x] T04 **Lite in the browser:** `lite.worker.js`, trimmed Pyodide (LK-061), JS mesh adapter (Q3), the WB-010 `build` message, `scripts/build-site.py` with pinned hashes — *proves:* a headless browser builds the cradle; size check ≤ 6 MB (WB-091); depends on T03.
- [x] T05 **The page, copied from Tenon's viewer** (Q1): copy `viewer/index.html` and its tests, then adapt: layouts, 3D view, Code pane with Python, workspace tabs and zip, parameter panel and variant presets (WB-030, WB-031), diagnostics with click-to-locate, tier badge (WB-005) — *proves:* layout parity and perf tests ported from Tenon (TOOL-044, TOOL-045); depends on T04.
- [x] T06 **Operation overlays:** recording (LK-030) and drawing (WB-035) — *proves:* overlay tests ported from Tenon TOOL-046; depends on T05.
- [ ] T07 **Requirements in Lite:** mesh fit and motion checks (LK-050, Q4), the runner choosing the backend, Requirements panel with **preview** labels (WB-060..WB-063) — *proves:* the cradle's R1–R13 in Lite agree with native on pass/fail, or are unverified; depends on T05.
- [ ] T08 **Lite printing checks** (port of Tenon's mesh judge) — *proves:* the cradle's R8 and mutants' print defects in Lite; depends on T07.
- [ ] T09 **Static site:** service worker caching, offline, no third-party requests (WB-095, WB-096), CSP as a `<meta>` tag (WB-095), GitHub Pages at tenoncad.com (Q9; the CI deploy job came first, with the hosting change) — *proves:* network test; depends on T05.

## W2: Full tier and export

- [ ] T10 **Full worker:** upstream OCP.wasm wheel pinned by hash (Q7), real cadquery + mortise in Pyodide, background load with progress, cache and remove (WB-003), capable-device check (WB-004, Q2), **Build with Full** from the `lite-unsupported` diagnostic — *proves:* a `fillet` design builds after loading Full; depends on T09.
- [ ] T11 **Exact tests in the page:** **Run exact** (WB-063) in Full — *proves:* Full's test document equals native `mortise test --json` for the cradle; depends on T10.
- [ ] T12 **Export:** `mortise export` (CLI) and Full's export for STEP, STL, 3MF; Lite's export menu states the requirement (WB-070..WB-072) — *proves:* acceptance criterion 6; depends on T10.

## W3: Native and the assistant

- [ ] T13 **`mortise serve`:** the Native backend over the same protocol, file watching, lock files read-only, tests after each build (WB-061) — *proves:* the page against a local server passes the same e2e tests; can start after T05.
- [ ] T14 **Assistant pane:** the `/assistant/v1/messages` endpoint in `mortise serve` with the person's key from their machine (WB-084), `--host` with a pairing code (WB-086), the static site's explanation (WB-088), Anthropic provider, context (WB-081), tools (WB-082), diffs (WB-083), the Lite supported-calls card — *proves:* acceptance criteria 8–10; depends on T07 (tests as a tool) and T13.
- [ ] T15 **Budgets in CI:** WB-090's timings, reported as Tenon TOOL-045c — *proves:* the report on each PR; depends on T10.
- [ ] ~~T16 Assistant relay~~ *Removed 2026-11-30 (ADR-0002).*

## Later (not part of this feature)

- [ ] T17 **Online assistant through Claude Platform OAuth** (Q10): people link their own Claude organization on Claude's approval page, with their own spend cap, and the assistant works on tenoncad.com without anyone handing over a key. Needs its own ADR first, showing it keeps ADR-0002's rule (no API key exists to see; the OAuth tokens are short-lived, revocable by the person, never logged, and held no longer than a request needs), and answering how the site's server authenticates (Workload Identity Federation) without a long-lived secret. Start when the OAuth beta ends or when a prototype answers those points.
