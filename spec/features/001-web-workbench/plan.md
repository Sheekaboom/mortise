# Plan: Feature 001, web workbench

## Approach

```
web/                     the static site (WB-095)
  index.html             page: a copy of Tenon's viewer/index.html, adapted (Q1)
  backend/
    lite.worker.js       Pyodide (trimmed) + mortise.lite as `cadquery` + manifold-3d
    full.worker.js       Pyodide + OCP.wasm + cadquery + mortise
    native.js            HTTP/WebSocket client for `mortise serve`
    protocol.md          the WB-010 interface, message formats
  assistant/             Assistant pane (page side): talks only to its own server (WB-084)
  sw.js                  service worker: caches Lite always, Full on request (WB-003)
src/mortise/lite/        the Lite kernel (pure Python): workplane.py, sketch.py, select.py,
                         ops.py (recording, LK-030), mesh.py (adapter to manifold: JS or native, Q3)
src/mortise/lite_checks/ mesh versions of the checks (LK-050, Q4)
src/mortise/serve.py     `mortise serve` (Native backend + the same site + /assistant/v1/messages
                         with the person's key from the environment or config)
netlify/functions/       the hosted assistant relay: one Netlify Function on tenoncad.com
                         (GitHub sign-in, each person's key in an encrypted cookie, forwarding; WB-087)
netlify.toml             site build, headers (wasm MIME, CSP limiting requests to the origin), redirects
tests/parity/            LK-040 cases: one script per case, run natively with cadquery and with lite
scripts/build-site.py    builds web/ into _site/: trims Pyodide (LK-061), pins wheels and hashes
```

- **One interface, three backends.** The page only speaks WB-010. Lite and Full are Web Workers with the same message protocol; Native is the same messages over HTTP. Tenon did the same with `tenon serve` and its wasm build (`/api/build` vs `tenon_build_ws`).
- **The Lite kernel is pure Python** over a small mesh adapter. Natively the adapter uses the `manifold3d` package, so the parity suite runs in ordinary CI without a browser. In the browser it calls manifold-3d's JavaScript build.
- **Faces are tracked by ID.** Every primitive and extrusion tags its triangles with a face ID and a face description (plane or axis); booleans keep manifold's per-triangle IDs; selectors read the descriptions. This is the hardest part of the kernel and goes first after the basic solids.
- **Checks in Lite reuse mortise's requirement runner** (`requirements.py` is pure Python) with a check backend chosen by `cq.__lite__`: the B-rep checks natively and in Full, the mesh checks in Lite.
- **The UI is a copy of Tenon's viewer** (Q1, answered): copy `viewer/index.html` and its tests, then adapt. It keeps the renderer, layouts (TOOL-044), workspace tabs (TOOL-047), Requirements panel (TOOL-053), overlays (TOOL-046), perf tests (TOOL-045). The editor gains Python highlighting. Scene, diagnostics and test documents change to mortise's formats.

## Data and interfaces touched

- `requirements.py`: choose the check backend; JSON test document gains `tier` and `exact` fields.
- `cli.py`: `mortise serve`, and `mortise export` (STEP/STL/3MF), used by Native and mirrored in Full.
- New wire formats in `web/backend/protocol.md`: scene (binary meshes + member metadata + operations), diagnostics, test document.

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| Lite and CadQuery disagree in subtle ways (plane conventions, `workplane()` origin, hole direction) | LK-011 lists them; parity cases for each; the example and its mutants as an end-to-end check (LK-041) |
| Face tracking through booleans is wrong, so `faces(">Z")` picks a different face | Selector parity cases on shapes after booleans; refuse (LK-003) selector forms not covered |
| Pyodide trimming breaks an import a design needs | Allow-list (LK-061) with a clear message; size budget leaves ~1 MB room |
| Full's upstream wheel is large (23.7 MB, ~12 s first load in Chrome) | Load only on request, in the background, cached (WB-003); budget in WB-090 |
| Lite's checks look authoritative | **preview** labels and no plain passes (WB-062, WB-063); approval never from the page (WB-064) |
| API keys leak | Keys never reach the browser: only `mortise serve` or the relay (per request, from the person's encrypted cookie) uses them (WB-084); the page talks only to its own origin (WB-096) |
| tenoncad.com moves from Tenon, so old Tenon share links (`#src=`) open the mortise page | The page recognises a Tenon share link and says Tenon is frozen, with a link to Tenon's Netlify address (WB-097) |
| A person's key leaks from the relay | Stateless relay; key only in an encrypted `HttpOnly` cookie, decrypted per request and never written; secret rotation revokes all; a dedicated, expiring, spend-capped key recommended (WB-087) |
| The maintenance cost Tenon's pivot meant to avoid comes back | Lite grows only with parity cases and a real need (LK-002); ADR-0001's revisit conditions |

## Decisions needing an ADR

- ADR-0001 (this feature's basis): two tiers. Proposed.
- ADR-0002: the hosted assistant relay. Proposed.
- Q3 and Q4 may need ADRs once measured.
