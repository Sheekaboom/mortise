# Open questions

Each entry: the question, why it matters, options, and the spec text it blocks. Answered questions move to the spec, an ADR or a feature plan, and are marked here with the answer.

**Q1 Where the UI code comes from.** *Answered 2026-11-29: copy Tenon's `viewer/index.html` and replace the Tenon-specific parts (scene format, diagnostics, operations, Requirements panel).* A shared package can come later if both keep changing. See plan.md.

**Q2 Which devices are "capable" of Full** (WB-004). `navigator.deviceMemory` is only in Chromium browsers and rounds down. Options: memory ≥ 4 GB; a timed trial load; always ask. Blocks WB-004's final wording.

**Q3 Calling manifold from Pyodide** (LK-060). Options: (a) the JavaScript `manifold-3d` package through Pyodide's `js` bridge, with a thin adapter so the same kernel also runs on the native `manifold3d` Python package for the parity suite; (b) a Pyodide build of the `manifold3d` Python package, if one exists or can be built small, which removes the adapter. Proposal: (a), revisit after a size check of (b).

**Q4 Lite's checks: port or rewrite?** (LK-050). Tenon's mesh judge is Rust. Options: port the needed parts to Python over manifold (one language with mortise, slower); compile Tenon's `verify`/`print3d` mesh code to wasm and call it (fast, but couples mortise to Tenon's Rust crates). Proposal: Python port of the fit and motion checks first, measure, then decide for printing checks.

**Q5 Preview STL from Lite.** WB-070 keeps all exports in Full and Native. Should Lite allow an STL of its mesh, marked "preview", for a quick test print? It is mesh-accurate to 0.02 mm, but would be printed without exact checks. Proposal: no for v1.

**Q6 The assistant without a server** (WB-084). *Answered 2026-11-30: no project key anywhere, not even on the host. Each person uses their own key: on a desktop, `mortise serve` reads it from their machine; on the web, they sign in and their key is kept in an encrypted cookie page scripts can't read (WB-086, WB-087, ADR-0002). Otherwise, no assistant (WB-088).*

**Q7 Which Full wheel.** *Answered 2026-11-29: the full upstream OCP.wasm build (`cadquery-ocp-novtk-OCP.wasm`, 23.7 MB for 7.9.3.1), pinned by version and hash.* It binds all of OCP, so every module mortise imports is there; the smaller CadQuery-only fork is not used.

**Q8 How people sign in to the relay** (WB-087). *Answered 2026-11-30: GitHub OAuth (profile only).*

**Q9 Where the site and relay are hosted.** *Answered 2026-11-30: Netlify, at tenoncad.com (the domain moves from Tenon, which is being frozen); the relay is a Netlify Function on the same origin.*

**Q10 Claude Platform OAuth instead of keys** (ADR-0002 option 5). Claude Platform OAuth apps (beta, "Linked billing") let a person approve the app on Claude's own page, with a spend cap, and revoke it later, without ever handing over a key. Open points: the app's server authenticates through Workload Identity Federation with an OpenID Connect identity provider (does Netlify Functions have one we can use?); approvers need the Admin or Billing role in an organization that pays for API use directly (a Claude subscription alone doesn't qualify); it's in beta. Proposal: ship the encrypted-cookie design, and prototype OAuth as a second sign-in option once the WIF question is answered.
