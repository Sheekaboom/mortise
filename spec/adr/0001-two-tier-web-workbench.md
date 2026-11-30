# ADR-0001: A two-tier web workbench (fast stand-in, full OpenCascade on demand)

- Status: Proposed
- Date: 2026-11-29
- Deciders: maintainer
- Requirements affected: WB-001..WB-005, LK-*

## Context

mortise designs are CadQuery scripts, checked with exact OpenCascade B-rep geometry. People want to develop them in a browser, on a computer and on a phone, with the model beside the code, the requirements results, and an AI assistant: the experience Tenon's viewer gave (Tenon `spec/architecture/33-tooling-and-ui-protocol.md`, TOOL-040..047 and TOOL-053).

CadQuery has no light runtime. Every CadQuery call is a call into OpenCascade, so real CadQuery in a browser means Pyodide plus an OpenCascade wheel compiled to WebAssembly:

| Piece | Download (compressed) | Unpacked |
|---|---|---|
| OCP for CadQuery (OCP.wasm `cadquery-ocp-novtk`, 7.9.3.1) | 23.7 MB | ~150 MB |
| Same, CadQuery-only build (yawkat/ocp-wasm-cadquery) | 17.9 MB | ~105–112 MB |
| Pyodide core (interpreter + stdlib) | ~5–6 MB | — |
| NumPy | ~3 MB | — |

Measured loads are about 6–10 s per page load even when cached, because the wasm compiles each time, and the unpacked OpenCascade needs 100 MB+ of memory. That is acceptable on a computer and marginal on a phone.

Most development edits are boxes, extrusions, holes, booleans and placements. They don't need exact B-rep to be seen and iterated on. Final checks, approval and export do.

## Options considered

1. **Full OpenCascade in the browser only.** One kernel, exact everywhere. But ~35 MB first load, 6–10 s every load, 100 MB+ memory: too slow for quick edits and risky on phones.
2. **Native only (`mortise serve` + a browser UI).** Fast and exact, ~1–2 MB page. But needs a Python + CadQuery install, so it doesn't work on a phone or a borrowed computer.
3. **A small stand-in kernel in the browser, full OpenCascade on demand, native when installed.** A `cadquery`-compatible module for a supported subset, on manifold-3d (exact-arithmetic mesh booleans, ~1 MB), in a trimmed Pyodide without NumPy: about 5 MB. The full stack loads only when asked. Native serves the same UI.
4. **MicroPython instead of Pyodide for the stand-in.** ~2 MB instead of ~5 MB, near-instant start. But it's a subset of Python, so a script could run in the browser and fail locally: a second source of drift on top of the geometry approximation.

## Decision

Option 3, with Pyodide (not MicroPython), as three **tiers** behind one UI and one backend interface:

- **Lite:** trimmed Pyodide + the stand-in `cadquery` module (the *Lite kernel*, `lite-kernel.md`) + manifold-3d. For developing. Results are previews.
- **Full:** Pyodide + OCP.wasm + real CadQuery + real mortise, loaded on request. For exact checks and export in the browser on a capable device.
- **Native:** the same page served by `mortise serve`, running CadQuery and mortise natively. Fastest and exact.

Exact (Full or Native) is the reference. The Lite kernel either reproduces CadQuery's result within stated tolerances or refuses the call with a message naming the tier that can run it. It never approximates silently.

## Consequences

- People can open a design on a phone and see it in a few seconds, and edit with ~1 s rebuilds.
- There are two geometry paths to keep aligned. A parity suite (LK-040) runs every supported call through both the Lite kernel and real CadQuery in CI. This is the same risk Tenon took with its preview kernel (Tenon ADR-0012). Two differences make it smaller: manifold's booleans are robust where Tenon's BSP kernel left holes, and the Lite kernel imitates an existing API instead of defining one.
- Requirements results in Lite are **previews** and never count as passes for approval or CI (WB-063). This follows AGENTS.md rule 1: checks are exact or say so.
- The Lite kernel is code to maintain as CadQuery adds API. Its supported subset grows only when a real design needs it (LK-002).
- Revisit if OCP.wasm becomes small and fast enough to load on a phone in under ~3 s (then drop Lite), or if most designs need calls Lite can't support (then drop Lite and lean on Full and Native).
