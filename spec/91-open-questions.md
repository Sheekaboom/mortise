# Open questions

Each entry: the question, why it matters, options, and the spec text it blocks. Answered questions move to the spec, an ADR or a feature plan, and are marked here with the answer.

**Q1 Where the UI code comes from.** *Answered 2026-11-29: copy Tenon's `viewer/index.html` and replace the Tenon-specific parts (scene format, diagnostics, operations, Requirements panel).* A shared package can come later if both keep changing. See plan.md.

**Q2 Which devices are "capable" of Full** (WB-004). `navigator.deviceMemory` is only in Chromium browsers and rounds down. Options: memory ≥ 4 GB; a timed trial load; always ask. Blocks WB-004's final wording.

**Q3 Calling manifold from Pyodide** (LK-060). *Answered 2026-11-30 (T04): the JavaScript `manifold-3d` package through Pyodide's bridge (`src/mortise/lite/_backend_js.py`), behind the same functions as the native `manifold3d` backend; the kernel above them is shared. A Pyodide build of `manifold3d` wasn't needed.*

**Q4 Lite's checks: port or rewrite?** (LK-050). Tenon's mesh judge is Rust. Options: port the needed parts to Python over manifold (one language with mortise, slower); compile Tenon's `verify`/`print3d` mesh code to wasm and call it (fast, but couples mortise to Tenon's Rust crates). Proposal: Python port of the fit and motion checks first, measure, then decide for printing checks.

**Q5 Preview STL from Lite.** WB-070 keeps all exports in Full and Native. Should Lite allow an STL of its mesh, marked "preview", for a quick test print? It is mesh-accurate to 0.02 mm, but would be printed without exact checks. Proposal: no for v1.

**Q6 The assistant without a server** (WB-084). *Answered 2026-11-30: no one but a key's owner and Anthropic may see a key, so there is no online assistant for now. It runs only through the person's own `mortise serve` (WB-086, ADR-0002).*

**Q7 Which Full wheel.** *Answered 2026-11-29: the full upstream OCP.wasm build (`cadquery-ocp-novtk-OCP.wasm`, 23.7 MB for 7.9.3.1), pinned by version and hash.* It binds all of OCP, so every module mortise imports is there; the smaller CadQuery-only fork is not used.

**Q8 How people sign in to the relay.** *Withdrawn 2026-11-30: there is no relay (ADR-0002).*

**Q9 Where the site is hosted.** *Answered 2026-11-30: GitHub Pages, at tenoncad.com (the domain moves from Tenon, which is being frozen); static files only, deployed by CI from `main`.* First answered Netlify the same day, then changed: Netlify's free plan charges credits per production deploy and per GB served and pauses every site when they run out (a first visit is about 3.6 MB, Full far more), while GitHub Pages is free for a public repository with a soft 100 GB a month, and CI already builds the site. Given up: deploy previews per pull request, and response headers (WB-095 says where those move).

**Q10 Claude Platform OAuth instead of keys** (ADR-0002 option 5; a later decision, since today there is no online assistant). Claude Platform OAuth apps (beta, "Linked billing") let a person approve the app on Claude's own page, with a spend cap, and revoke it later, without ever handing over a key. Open points: the app's server authenticates through Workload Identity Federation with an OpenID Connect identity provider (the site is on GitHub Pages, which has no server functions, so T17 needs somewhere to run that server); approvers need the Admin or Billing role in an organization that pays for API use directly (a Claude subscription alone doesn't qualify); it's in beta. Also to confirm: the app's server would hold the person's OAuth tokens (not a key) while it calls the API. *Decided 2026-11-30: allowed as a future task (feature 001 T17), after its own ADR.*
