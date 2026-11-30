# ADR-0002: API keys stay on their owner's machine; no online assistant for now

- Status: Accepted
- Date: 2026-11-30
- Deciders: maintainer
- Requirements affected: WB-084, WB-086, WB-087 (removed), WB-088, WB-095, WB-096

## Context

The workbench's building, checking and export run entirely in the browser (ADR-0001). The AI assistant can't: calling a model needs credentials. The maintainer's rule: **no one besides a key's owner and Anthropic may ever see the key.** That rules out the website, its host (Netlify when this was written; GitHub Pages since, Q9), the maintainer, and the page's own scripts.

## Options considered

1. **A key typed into the page or stored by it.** Page scripts, and anyone who can change them, see it. Rejected.
2. **A project key in the host's secret store, used through a relay.** The host and the maintainer hold the key. Rejected.
3. **Each person's key in an encrypted cookie, decrypted per request by a relay.** The key passes through the relay on every request, so whoever runs or can change the relay could read it. Rejected.
4. **The key on its owner's machine, used only by `mortise serve`.** Only the owner's computer and Anthropic see it. The assistant is unavailable on the public website.
5. **Claude Platform OAuth (beta, "Linked billing").** No key is handed over at all: a person approves the app on Claude's own page. Not chosen now (beta; needs Workload Identity Federation from the app's server; approvers need an API-paying organization). Allowed later (Q10, T17).

## Decision

Option 4. The assistant exists only on a page served by the person's own `mortise serve`, which reads their key from their machine and sends it only to Anthropic. The public site has no assistant, no key field, no sign-in and no server functions.

## Consequences

- No key ever touches the website, its host, the maintainer or the page.
- The public site becomes purely static again (WB-095), with nothing to operate or pay for.
- People who want the assistant install mortise. They can reach their own `mortise serve` from their phone over a private network, behind a pairing code (WB-086).
- People on phones without their own computer get Lite and Full, but no assistant. Outside agents (Claude Code, the Claude apps) can still edit the files and run `mortise test`.
- Claude Platform OAuth is allowed as a future task (Q10, feature 001 T17). It needs its own ADR showing it keeps this rule: no API key is handed over, and the short-lived OAuth tokens are revocable by the person and never logged.
