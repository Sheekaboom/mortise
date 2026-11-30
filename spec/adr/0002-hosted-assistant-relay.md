# ADR-0002: Each person's own key, never the page's or the host's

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
4. **A hosted relay on the site's own origin.** One serverless function holds a key, checks a signed-in session, and forwards to the provider. Holding a project key in the host's secret store was rejected by the maintainer: the key belongs to each person. The page only talks to its own origin.
5. **The provider's own sign-in for third-party apps,** so each person uses their own account without a key. Best if it exists, but we can't depend on it today.

## Decision

Each person uses their **own** key; no project key exists anywhere, including the host's settings (the maintainer's rule, 2026-11-30). On the desktop, `mortise serve` reads it from the person's machine. On the web, a variant of option 4: a stateless Netlify Function at tenoncad.com, after GitHub sign-in, keeps the person's key in an AES-256-GCM-encrypted, `HttpOnly` cookie in their own browser, decrypts it only for the length of a request, and stores nothing (WB-087). Without a key, there is no assistant (WB-088). Both implement the same endpoint on the page's origin (`/assistant/v1/messages`), so the page's code doesn't change between them. The relay is optional infrastructure: everything except the assistant works without it.

## Consequences

- People can use the assistant on a phone, after signing in, without a key anywhere near the browser.
- Each person pays for their own use, so there's no shared bill to protect and no allow-list or spend cap is needed; the relay still rate-limits per person. A dedicated, expiring, spend-capped key is recommended (WB-087).
- The key passes through the relay's memory on every request, and anyone who had both a stolen cookie and the server's encryption secret could decrypt it. Rotating the secret revokes every stored key at once.
- The site is no longer purely static files: one function is added. It stays small (forwarding only; tools run in the page) and has its own tests (acceptance criterion 10).
- Sign-in is GitHub OAuth (Q8) and the host is Netlify at tenoncad.com (Q9), so the relay is a Netlify Function. The host holds only the GitHub OAuth client secret and the cookie secrets, never a Claude key.
- Revisit for option 5: Claude Platform OAuth apps now exist in beta (Linked billing): a person approves the app on Claude's own page, with a spend cap, and never hands over a key. It needs the app's server to authenticate through Workload Identity Federation and people with an API-paying organization (Q10).
