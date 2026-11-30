# mortise specification

How mortise is specified, borrowed from [Tenon](https://github.com/Sheekaboom/tenon)'s spec process (`spec/process/40-development-process.md` there):

- **Behaviour changes start here,** with stable requirement IDs, then tests, then code. Commits and PRs name the IDs they implement.
- **Decisions get an ADR** in [`adr/`](adr/), using Tenon's template: context, options, decision, consequences.
- **Work is planned in feature folders** in [`features/`](features/): `spec.md` (goal, stories, acceptance), `plan.md` (approach, risks), `tasks.md` (one PR per task, in order).
- **Ambiguities go to [`91-open-questions.md`](91-open-questions.md),** never silently decided in code.
- RFC 2119 keywords (MUST, SHOULD, MAY) are normative.

## Documents

| Document | What it covers | IDs |
|---|---|---|
| [workbench.md](workbench.md) | The web workbench: editor, viewer, requirements and AI assistant, on three backends (Lite, Full, Native) | WB |
| [lite-kernel.md](lite-kernel.md) | The Lite tier's CadQuery stand-in: the supported API, its geometry, and how it is kept faithful to CadQuery | LK |
| [lite-differences.md](lite-differences.md) | Accepted differences between the Lite kernel and CadQuery (LK-042) | — |
| [adr/0001-two-tier-web-workbench.md](adr/0001-two-tier-web-workbench.md) | Why a fast stand-in tier plus a full OpenCascade tier | — |
| [adr/0002-keys-stay-with-owner.md](adr/0002-keys-stay-with-owner.md) | API keys stay on their owner's machine; the assistant runs only through `mortise serve` | — |
| [features/001-web-workbench/](features/001-web-workbench/) | The first milestone's plan and tasks | — |
| [91-open-questions.md](91-open-questions.md) | Open questions | Q |

The checks and `mortise test` themselves are specified by their docstrings, `docs/requirements-card.md` and the tests for now. They move here when they next change.
