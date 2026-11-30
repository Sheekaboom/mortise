# mortise

**Requirements and exact design checks for [CadQuery](https://github.com/CadQuery/cadquery) models.**

Say what a design must do, in plain sentences a person approves. Then prove it on the design's exact OpenCascade geometry, for every configuration you'll build:

```
$ mortise test examples/rack_cradle
examples/rack_cradle/rack_1u_cradle.req.py  (3 variants)
  R1    pass  Holds a Lenovo M720q Tiny (179 x 183 x 34.5 mm)
  R2    pass  Fits one 1U slot of a 10-inch rack
  R4    pass  The computer slides in from the back after the halves are joined
  R6    pass  The halves are fixed to each other directly, sideways and front to back, …
  R8    pass  Every part prints on a Prusa MK4 in PETG without supports
  R13   pass  The halves' joint has printing clearance: they can shift at least 0.05 mm …
  …
  12 must pass, 1 should manual  →  exit 0
```

A failure says what, where and how much, for example:

```
  R4    FAIL  The computer slides in from the back after the halves are joined
          [keystone='left'] `computer` is blocked by `left` after 2.5 mm, moving +Y (out the back)
```

It grew out of [Tenon](https://github.com/Sheekaboom/ahdl), a CAD language designed for AI. In head-to-head tests, models designed at least as well in CadQuery as in Tenon. What made the difference in both was the requirements and the checks, so mortise keeps those and drops the language.

## What it checks

- **Fit:** `matches` (a stand-in is the real object's size), `inside` (a region such as a 1U rack slot), `clear` / `interferes`, `touches`, `gap`.
- **Assembly and retention:** `insertable` (it slides in that way without hitting anything), `retained` (it can't move more than *n* mm), `play` (how far it moves before it touches). These are exact swept-volume checks: a thin wall can't be tunnelled through, and sliding along a face isn't a collision.
- **Printing:** `print_passes`, which checks walls, knife edges, overhangs (slope reach, flat ledges, bridges, floating areas), small holes, first layer, bed size and closed solids. It works on B-rep faces, so the top of a round hole counts as held, and a 0.01 mm sliver is found exactly.
- **Requirements:** `require(...)`, `manual(...)` and `subject(...)`, run per variant.
  - `mortise test` has `--json`, `--only`, `--tag`, `--strict`, `--locked` (for CI), `--approve` and `--record` (for a person).
  - Approval locks each requirement's exact wording and code. Any change shows until a person re-approves it.
- **Scoring:** `mortise score` runs the requirements against broken and harmless copies of the design. It reports how many defects they catch and how many good designs they wrongly reject.

## Quick start

```sh
pip install -e .            # needs cadquery
mortise test examples/rack_cradle
mortise score examples/rack_cradle/rack_1u_cradle.req.py --mutants examples/rack_cradle/mutants.toml
```

- **Writing requirements:** [docs/requirements-card.md](docs/requirements-card.md) is the compact card for AI agents.
- **The worked example:** [examples/rack_cradle](examples/rack_cradle), a two-piece printed 1U rack mount with dovetails, a keystone jack and a rear bar.

## How good are the example's requirements?

`mortise score` ran the cradle's requirements against 24 broken copies of the design and 12 harmless ones (the set Tenon was scored with):

| | |
|---|---|
| Broken copies rejected | **24 / 24** (fit 7/7, assembly 5/5, retention 3/3, service 2/2, manufacture 5/5, variants 2/2) |
| Harmless copies wrongly rejected | **0 / 12** |
| Score | **1.0** |

Tenon's requirements caught 23 of the same 24, and its mesh-based judge missed a 0.02 mm knife edge that these exact checks find. Scoring takes about 14 minutes on 2 cores.

## Status

Version 0.1, early. Not yet done:
- rotation (hinges, swing);
- loads and strength (use `manual(...)`);
- a print orientation other than as modelled;
- STEP input for designs from other tools.

Planned: a web workbench (code, live 3D view, requirements and an AI assistant) that runs on a phone with a small CadQuery stand-in and loads full OpenCascade for exact checks and export. See [spec/workbench.md](spec/workbench.md). Its CadQuery stand-in, `mortise.lite`, has started (`pip install -e ".[lite]"`).
