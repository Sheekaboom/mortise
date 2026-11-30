# Feature 001: Web workbench (Lite first, then Full and Native)

- **Goal:** develop a CadQuery design and its requirements in a browser on a phone or a computer, seeing the model update in about a second, with exact checks and export one click away.
- **Milestone:** W1 (Lite + UI), W2 (Full + export), W3 (Native + assistant over the server).
- **Requirements implemented:** WB-001..WB-097, LK-001..LK-061 ([workbench.md](../../workbench.md), [lite-kernel.md](../../lite-kernel.md)).

## User stories

- As a maker on my phone, I open a shared link to a design, change a parameter, and see the part change in a few seconds, without installing anything.
- As a designer at a computer, I edit a CadQuery file and see the model, the overlay of the line I'm on, and which requirements pass, about a second after I stop typing.
- As a designer about to print, I load the full kernel, run the requirements exactly, and download STEP and 3MF files.
- As a designer with mortise installed, I run `mortise serve examples/rack_cradle` and get the same page with native speed and exact results after every build.
- As a designer (on my phone through the relay after signing in, or on my desktop through `mortise serve`), I ask the assistant "make the dovetails 0.2 mm looser and check R13", review its diff, accept it, and see the requirement re-run.
- As a reviewer, I can tell at a glance whether a result is a preview or exact.

## Acceptance criteria

1. The rack cradle example builds in Lite for all three variants, within LK-040's tolerances of the exact build (parity CI job green).
2. Every LK-001 call has parity cases, and CI runs them against real CadQuery.
3. A script using `fillet` shows the `lite-unsupported` diagnostic with **Build with Full**, and builds after Full loads.
4. Lite's first-visit download is ≤ 6 MB (CI size check, WB-091); later visits show the cradle in ≤ 3 s desktop (CI timing, WB-092).
5. In Lite, the Requirements panel shows the cradle's R1–R13 with **preview** labels, and **Run exact** in Full gives the same pass/fail as `mortise test` natively.
6. STEP, STL and 3MF exported from Full re-import natively with the same solids as the native export: volume within 1e-6 relative and bounding box within 0.001 mm for STEP, and within LK-012's chord error for STL and 3MF.
7. Desktop and phone layouts pass the Tenon-derived layout tests (pane parity, breakpoint, tab counts, click-to-locate).
8. The assistant, given the cradle and "make the dovetail play 0.2 mm", proposes a diff to `DT_PLAY` and nothing else, and R13 still passes after it's applied (recorded eval, one run per model).
9. The page makes no request to any origin but its own, and no API key ever appears in the page, its storage or its network traffic (network and storage test, WB-084, WB-096).
10. The relay rejects a request without a session or without a valid key cookie (401), a key cookie from another GitHub user (401), a request from another origin, or naming a model not allowed (400); a key never appears in its logs, responses or anything it writes; rotating the encryption secret makes old key cookies unusable (relay tests, WB-087).

## Out of scope (for this feature)

- Rotation checks, STEP input, print orientation (mortise core roadmap).
- Real-time collaboration, and accounts beyond the relay's GitHub sign-in.
- A VS Code extension (the workbench page could later be hosted in one, as Tenon planned).
- Lite support for fillets, chamfers, shells, lofts, sweeps and text.
