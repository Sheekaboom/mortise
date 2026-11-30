# ADR-0002: The assistant's key sits in a same-origin relay, never in the page

- Status: Proposed
- Date: 2026-11-29
- Deciders: maintainer
- Requirements affected: WB-084, WB-086, WB-087, WB-095, WB-096

## Context

The workbench's building, checking and export run entirely in the browser (ADR-0001). The AI assistant can't: calling a model needs an API key, and anything a page can use, anyone using the page can read. The maintainer's rule: **an API key in the browser is never acceptable**, whether typed in, stored or embedded.

On a desktop with mortise installed, `mortise serve` can hold the person's own key. On a phone, or any browser using the static site, there is no local server.

## Options considered

1. **A key typed into the page.** Rejected by the rule above.
2. **No assistant on the static site.** Simple and fully client-side, but phones get no assistant.
3. **A model running in the browser** (WebLLM and similar). No key, but hundreds of MB to several GB to download, and far weaker at CAD code. Not realistic on phones.
4. **A hosted relay on the site's own origin.** One serverless function holds the key in the host's secret store, checks a signed-in session and an allow-list, enforces spend limits, and forwards to the provider. The page only talks to its own origin.
5. **The provider's own sign-in for third-party apps,** so each person uses their own account without a key. Best if it exists, but we can't depend on it today.

## Decision

Option 4 for the static site (a Netlify Function at tenoncad.com, GitHub sign-in), and `mortise serve` with the person's own key on the desktop. Both implement the same endpoint on the page's origin (`/assistant/v1/messages`), so the page's code doesn't change between them. The relay is optional infrastructure: everything except the assistant works without it.

## Consequences

- People can use the assistant on a phone, after signing in, without a key anywhere near the browser.
- Someone runs and pays for the relay. The allow-list, per-person limits, a monthly cap and an off switch (WB-087) bound the cost and keep strangers out.
- The site is no longer purely static files: one function is added. It stays small (forwarding only; tools run in the page) and has its own tests (acceptance criterion 10).
- Sign-in is GitHub OAuth (Q8) and the host is Netlify at tenoncad.com (Q9), so the relay is a Netlify Function. The OAuth client secret is a second secret to keep in the host's store.
- Revisit if the provider offers sign-in for third-party apps (option 5): then each person would use their own account, and the relay could go.
