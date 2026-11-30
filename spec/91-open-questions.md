# Open questions

Each entry: the question, why it matters, options, and the spec text it blocks. Answered questions move to the spec, an ADR or a feature plan, and are marked here with the answer.

**Q1 Where the UI code comes from.** *Answered 2026-11-29: copy Tenon's `viewer/index.html` and replace the Tenon-specific parts (scene format, diagnostics, operations, Requirements panel).* A shared package can come later if both keep changing. See plan.md.

**Q2 Which devices are "capable" of Full** (WB-004). `navigator.deviceMemory` is only in Chromium browsers and rounds down. Options: memory ≥ 4 GB; a timed trial load; always ask. Blocks WB-004's final wording.

**Q3 Calling manifold from Pyodide** (LK-060). Options: (a) the JavaScript `manifold-3d` package through Pyodide's `js` bridge, with a thin adapter so the same kernel also runs on the native `manifold3d` Python package for the parity suite; (b) a Pyodide build of the `manifold3d` Python package, if one exists or can be built small, which removes the adapter. Proposal: (a), revisit after a size check of (b).

**Q4 Lite's checks: port or rewrite?** (LK-050). Tenon's mesh judge is Rust. Options: port the needed parts to Python over manifold (one language with mortise, slower); compile Tenon's `verify`/`print3d` mesh code to wasm and call it (fast, but couples mortise to Tenon's Rust crates). Proposal: Python port of the fit and motion checks first, measure, then decide for printing checks.

**Q5 Preview STL from Lite.** WB-070 keeps all exports in Full and Native. Should Lite allow an STL of its mesh, marked "preview", for a quick test print? It is mesh-accurate to 0.02 mm, but would be printed without exact checks. Proposal: no for v1.

**Q6 The assistant without a server** (WB-084). *Answered 2026-11-29: API keys never go in the browser. On a desktop with `mortise serve`, the local server holds the key; on the static site, a hosted relay on the same origin holds it, behind sign-in (WB-086, WB-087, ADR-0002).*

**Q7 Which Full wheel.** *Answered 2026-11-29: the full upstream OCP.wasm build (`cadquery-ocp-novtk-OCP.wasm`, 23.7 MB for 7.9.3.1), pinned by version and hash.* It binds all of OCP, so every module mortise imports is there; the smaller CadQuery-only fork is not used.

**Q8 How people sign in to the relay** (WB-087). Options: GitHub OAuth (the people who'd use it have GitHub accounts; the allow-list is GitHub user names); email magic links (no third-party account, needs an email sender); the host's built-in identity (e.g. Netlify Identity or Cloudflare Access: least code, ties the relay to that host). Proposal: GitHub OAuth. Blocks feature 001 T16.

**Q9 Where the site and relay are hosted.** Tenon's site is on Netlify. Options: Netlify (static site + Functions, streaming responses supported); Cloudflare Pages + Workers (streaming, free tier, Access for sign-in). Either keeps one origin. Proposal: Netlify, to match Tenon, unless streaming limits get in the way. Blocks T09 and T16.
