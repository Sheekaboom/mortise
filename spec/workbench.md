# The mortise web workbench

A browser page for developing CadQuery designs and their requirements: code beside a live 3D model, the requirements results, and an AI assistant. It runs on a computer or a phone with nothing installed, and loads the full OpenCascade stack only when exact results or exports are wanted ([ADR-0001](adr/0001-two-tier-web-workbench.md)).

Tenon's viewer is the model to follow (`viewer/index.html` and `spec/architecture/33-tooling-and-ui-protocol.md` in [Sheekaboom/tenon](https://github.com/Sheekaboom/tenon)). Where a requirement below says "as Tenon TOOL-0xx", it adopts that requirement's behaviour, with Tenon's names replaced by mortise's.

## 1. Tiers

**WB-001** The workbench MUST run a design on one of three **tiers**, behind the same page:

| Tier | Runs | Geometry | Download | For |
|---|---|---|---|---|
| **Lite** | Pyodide (trimmed) + the Lite kernel on manifold-3d, in a Web Worker | mesh preview (LK tolerances) | ≤ 6 MB first visit, then cached | developing, on any device |
| **Full** | Pyodide + OCP.wasm (upstream `cadquery-ocp-novtk` wheel) + CadQuery + mortise, in a Web Worker | exact B-rep | ~30–35 MB first visit, then cached | exact checks and export in the browser |
| **Native** | `mortise serve` on the person's machine | exact B-rep | ~1–2 MB page | daily work where mortise is installed |

**WB-002** Lite MUST be the default for a page served as a static site. Native MUST be the default when the page is served by `mortise serve`.

**WB-003** **Loading Full.** Full MUST load only when the person asks: an explicit **Load full** action, or an action that needs it (export, exact test) after a confirmation that states the download size. The page MUST:
- start Full's download in a separate worker, so Lite keeps working while it loads, and show progress;
- recommend Full only on capable devices (WB-004), and still allow it elsewhere after a warning;
- cache Full's files (Cache Storage, through a service worker) so later visits don't download them again, and offer **Remove full download** in settings.

**WB-004** A device is **capable** when it reports at least 4 GB of memory (`navigator.deviceMemory` ≥ 4) or does not report memory and is not a phone layout (WB-020). The threshold is an open question (Q2).

**WB-005** **Switching.** The person MUST be able to switch the tier used for builds at any time (Lite, Full once loaded, Native when connected). The tier in use MUST be shown at all times next to the build button, with a short note for Lite: "preview". A switch MUST rebuild with the new tier and keep the camera, selection and open files.

**WB-006** Lite and Full MUST run the person's code in a Web Worker, never on the page's main thread (Tenon TOOL-045a). A running build MUST be cancellable; cancelling MUST terminate the worker and restart it, and a restarted worker MUST NOT re-download cached files.

## 2. Backend interface

**WB-010** All three tiers MUST implement one interface, so the page doesn't depend on which tier runs:

- `build(workspace, params) → scene`: runs the main file's `build(**params)` and returns its members as meshes, with each member's name, bounding box, operations (WB-035) and diagnostics.
- `test(workspace, requirements_file, options) → test document`: runs `mortise test` (`--json` form) for one requirements file.
- `export(workspace, params, member, format) → file` (Full and Native only, WB-070).
- `capabilities() → {tier, exact, formats, version}`.

**WB-011** A **workspace** is as Tenon TOOL-047: a set of files with paths relative to one root and one main file. Here the files are `.py` designs, `*.req.py` requirements files, and `NAME.req.lock` files (read-only). Imports between workspace files (`import shelf` beside `shelf.req.py`) MUST resolve against the workspace only in Lite and Full, never the network.

**WB-012** A scene MUST say which tier built it and whether its geometry is exact. Meshes MUST be sent as binary arrays (positions, indices, per-face group IDs), not JSON numbers, and transferred, not copied, from the worker.

**WB-013** Diagnostics MUST carry file, line, column and a message. A Python exception in the design MUST become a diagnostic at the deepest frame inside the workspace's files, with the exception's type and message. A call the Lite kernel doesn't support MUST be a diagnostic of kind `lite-unsupported` that names the call and offers **Build with Full** (LK-003).

## 3. Layout and editing

**WB-020** The page MUST have a desktop layout and a phone layout with the same actions, as Tenon TOOL-044 (panes **3D**, **Code**, **Info**; the 760 CSS px breakpoint; the rail and the tab bar; click-to-locate), plus a fourth pane, **Assistant** (WB-080).

**WB-021** Responsiveness MUST meet Tenon TOOL-045's targets for input, typing, gestures and main-thread tasks. Build time targets are in WB-090.

**WB-022** Files MUST work as Tenon TOOL-047: one tab per file, main first, requirements files marked, per-file cursor and scroll, saving in the browser, share links, and download/open of a `.zip` of the workspace.

**WB-023** The Code pane MUST highlight Python and SHOULD offer completion for the CadQuery calls the Lite kernel supports and the mortise check functions, with their signatures.

**WB-024** Builds MUST run on **Build** (button, Ctrl/Cmd+Enter) and MAY run automatically after input pauses (setting, default on for Lite, off for Full). A result for text that has since changed MUST be discarded.

## 4. Parameters and variants

**WB-030** The Info pane MUST show a parameter panel for the main file's entry function: `build` if the file defines it; else the function a requirements file's `subject(...)` names; else the last top-level public function whose parameters (at least one) all have defaults; else the last public function with no parameters. It shows one control per keyword parameter with a literal default (number field for `int` and `float`, checkbox for `bool`, dropdown for a `str` default whose allowed values the function's annotation or a `PARAMS` dict lists, text otherwise). Changing a value MUST rebuild.

**WB-031** When a requirements file's `subject(..., variants=[...])` lists variants, the panel MUST offer them as presets, so the 3D view can show exactly the variant a requirement failed on (fixes Tenon's open item "the 3D view shows `main`, not the chosen variant").

## 5. Seeing what code does

**WB-035** **Operation overlays** MUST work as Tenon TOOL-046 for the calls the Lite kernel records: pointing at a CadQuery call in the Code pane draws the shape before (dashed) and after (solid) that call, with a one-line description, e.g. `Line 62 · extrude 8 mm along -Y · 3 instances`. Lite MUST record these (LK-030). Full and Native MAY record them later; until then the overlay says "overlays are available in Lite".

**WB-036** Selecting a member in the 3D view MUST select it in the member tree and show its name, bounding box (mm), volume, and the tier's accuracy for those numbers.

**WB-037** A **measure** tool MUST give the distance between two picked points, faces or edges, and say whether the value is exact (Full, Native) or from the mesh (Lite).

## 6. Requirements

**WB-060** The workbench MUST show a **Requirements** panel when the workspace has a `*.req.py` file, as Tenon TOOL-053: file chooser, variant switcher, each requirement's ID, text, status and reason; choosing a failure opens its line and selects the member it names, with its point and free directions drawn.

**WB-061** Tests MUST run after each build in Native and when asked in Lite and Full (they can take seconds per variant).

**WB-062** In Lite, the checks MUST run on meshes with the tolerances in LK-050, and every result MUST be labelled **preview**. A check Lite can't run MUST be **unverified (needs Full)**, never a pass (AGENTS.md rules 1–2).

**WB-063** Preview results MUST NOT be shown as plain passes. A summary line in Lite MUST read, e.g., "11 of 12 must pass (preview) · Run exact" where **Run exact** uses Full or Native.

**WB-064** Approval and recording (`--approve`, `--record`) MUST NOT be possible from the page, in any tier. The panel shows `changed` marks from the lock file when it has one.

## 7. Export

**WB-070** Export MUST require Full or Native. Formats: STEP and STL per member, 3MF with every printed member, and the workspace `.zip`. In Lite, the export menu MUST show these with "Load full to export (~30 MB)".

**WB-071** Lite MUST still allow downloading the workspace `.zip` and a PNG of the 3D view.

**WB-072** **Running locally.** The page MUST give the commands to run the downloaded workspace on a computer: `pip install mortise`, `mortise test`, `mortise serve`.

## 8. AI assistant

**WB-080** An **Assistant** pane MUST let a person ask an AI model to explain, write or change the design and its requirements.

**WB-081** **What the assistant sees:** the workspace's files, the latest diagnostics, a summary of the latest scene (members, bounding boxes, tier), the latest requirements results, and on request a PNG of the 3D view. It MUST be given `docs/requirements-card.md` and a short card listing the Lite kernel's supported calls (LK-001), so it writes code Lite can build.

**WB-082** **What it can do,** as tools: read a file; propose an edit as a diff; build; run tests; take a view snapshot. It MUST NOT approve or record requirements (WB-064), and MUST NOT download Full without the person's confirmation.

**WB-083** **Edits are proposals.** Each edit MUST show as a diff in the Code pane that the person accepts or rejects. An **Apply automatically** setting MAY let the assistant apply edits and rebuild in a loop, at most 6 builds per request (the iteration budget from the Tenon/CadQuery comparison), stopping when the person types.

**WB-084** **Models and keys.** The assistant MUST work through a provider interface. The first provider is the Anthropic Messages API. **No one but the key's owner and the provider may ever see an API key** ([ADR-0002](adr/0002-keys-stay-with-owner.md)):
- A key MUST stay on its owner's own machine, read by `mortise serve` from the `ANTHROPIC_API_KEY` environment variable or `~/.config/mortise/serve.toml` (readable only by its owner). It MUST be sent only to the provider's API, over HTTPS.
- The page MUST NOT ask for, accept, read, store or send a key, in any tier or setting. There is no key field anywhere, and no key in any cookie, browser storage, URL, file or log.
- The page sends the assistant's messages to `POST /assistant/v1/messages` on its own origin, which exists only when the page is served by `mortise serve` (request and streamed response in the provider's Messages format, minus any credentials). `mortise serve` adds the key and calls the provider.
- `mortise serve` MUST NOT send the key, or any part of it, to the page, in responses, errors or logs the page can read, and MUST NOT write it to any log or file.
- The page MUST work fully without the assistant.

**WB-086** **Where the assistant is available.** Only on a page served by the person's own `mortise serve`, with the person's own key:
- `mortise serve` MUST listen only on `127.0.0.1` by default.
- `--host ADDRESS` MAY expose it to a private network, so the person can open their own workbench from their phone (for example over Tailscale). The key still never leaves the machine, but anyone who can reach the address could use it, so `--host` MUST require a pairing code printed in the terminal, entered once per device and held in an `HttpOnly` session cookie (the code and cookie are not the key and never contain it). `mortise serve` MUST refuse `--host` with a public address unless `--allow-public` is also given, and warn when it is.
- On the static site (tenoncad.com, or any host), the assistant does not exist (WB-088).

**WB-087** *Removed 2026-11-30: the hosted assistant relay. No online service handles keys (ADR-0002).*

**WB-088** **Assistant off.** On the static site the Assistant pane MUST say that the assistant runs only through `mortise serve` on the person's own computer, with the commands to install and start it, and MUST offer nothing else (no key field, no sign-in). `mortise serve` without a key MUST show the same explanation, with how to set `ANTHROPIC_API_KEY`.

**WB-085** Conversation history MUST be kept per workspace in the browser and included when the workspace is downloaded only if the person chooses.

## 9. Budgets

**WB-090** On Tenon's reference hardware (TOOL-045), with the rack cradle example:

| | Desktop | Phone |
|---|---|---|
| Lite: first visit to an interactive editor (examples, cold cache, 20 Mbit/s) | ≤ 4 s | ≤ 8 s |
| Lite: later visits to the first model shown | ≤ 3 s | ≤ 6 s |
| Lite: rebuild after an edit (one variant) | ≤ 1 s | ≤ 3 s |
| Lite: requirements preview (one variant) | ≤ 5 s | ≤ 15 s |
| Full: load with cached files, to ready | ≤ 15 s | ≤ 30 s |
| Full: rebuild after an edit (one variant) | ≤ 3 s | — |

**WB-091** Lite's first-visit download MUST stay ≤ 6 MB compressed, measured in CI from the built site. Full's MUST be reported in CI, not limited.

**WB-092** CI MUST measure the budgets above that it can (download sizes, Lite build and test times with 4× CPU throttling for the phone column) and report them as Tenon TOOL-045c does.

## 10. Hosting

**WB-095** The site is hosted on **GitHub Pages** at **tenoncad.com** (Q9). CI deploys the site it built and tested, from `main`, only after every CI job passes; pull requests are checked by CI's browser tests instead of a preview site. It MUST be static files only, with no server functions, so it can be hosted anywhere and opened offline once cached. GitHub Pages can't set response headers, so anything the site needs from headers MUST come from the page itself (the Content-Security-Policy of WB-096 as a `<meta>` tag) or its service worker (cross-origin isolation, if Full needs it). `mortise serve` MUST serve the same files plus the Native backend and the assistant endpoint (WB-084).

**WB-096** The page MUST NOT make requests to any other origin at run time, including the AI provider (only `mortise serve` calls it, WB-084). Pyodide, the wheels and manifold MUST be served from the page's own origin, with pinned versions and hashes.

**WB-097** **Tenon links.** tenoncad.com served Tenon until Tenon was frozen. A URL whose fragment is a Tenon share link (`#src=` or `#ws=` holding `.tenon` files) MUST open a notice that Tenon is frozen, with a link to the same design on Tenon's Netlify address, instead of loading it as a mortise workspace.
