# mortise requirements card (for AI agents)

`mortise` checks CadQuery designs against **requirements**: what the design must do, in sentences a person approves and checks `mortise test` proves on the exact OpenCascade geometry. Write the requirements **before** the design. The design is done when every `must` passes for every variant.

## 1. Files

```
shelf.py          # the design: build(**params) -> {"member": shape, ...}
shelf.req.py      # the requirements (this card)
shelf.req.lock    # written by a person's --approve; never edit it
```

**The design** is ordinary CadQuery. A function returns its members as a dict. Values are `cq.Workplane`/`cq.Shape`, or lists of them, in mm and in their assembled positions. Return **stand-ins** for the real objects it holds (the computer, the router), and for screws that join parts (`"joint_fasteners": [shank cylinders in their holes]`). The requirements test the design only through these names.

```python
from mortise import require, subject, manual, matches, inside, insertable, retained, play, touches, clear
from mortise import print_passes, box, part, world_box, rack_space, X, Y, Z
import shelf                                        # the design, beside this file

ROUTER = box((0, 260), (0, 135), (0, 38), name="AX55 router")   # fixture: TP-Link AX55, measured

s = subject(shelf.build, variants=[{"width": w} for w in (300, 450)])   # every configuration you'll build

def printed(m):                                     # helpers take the variant m
    return [m.board, m.lip]

require("R1", lambda m: matches(m.router, ROUTER),
        text="Holds the TP-Link AX55 router", source="Measured 2026-11-02")
require("R2", lambda m: retained(m.router, by=printed(m), play=3),
        text="The router can't slide or be knocked off", why="Shoulder height by a doorway")
require("R3", manual("Hang it on the studs and pull down hard"),
        text="Holds 10 kg on the wall", why="Router plus cables, with margin")
```

- **`require(id, check, text=…, why=, source=, priority="must"|"should", tags=[…])`**
  - `check` is `lambda m: …`, a function of one variant, or `manual("how a person checks it")`.
  - `m.<member>` gives a member; `m.params` gives the variant's parameters.
  - It returns a check (below), a bool, or a comparison of a measurement.
  - An exception makes the requirement **unverified**, never a pass.
- **`text`** is one plain sentence a non-expert can approve. `why` and `source` say where the numbers come from.
- **Run:** `mortise test shelf.req.py --json`. Exit 0 means every `must` passes; 2 means one doesn't, or the design doesn't build or load; 1 means the requirements file itself is broken.
- **Approval:** a person runs `--approve` and `--record ID "note"`. **Never run either yourself.** CI runs `--locked`.

## 2. Checks

| Call | Passes when |
|---|---|
| `matches(x, fixture)` | `x` is the fixture's size (±0.1 mm per axis) and volume (moved, not rotated) |
| `inside(x, region)` | all of `x` (a part or list) is inside the region, e.g. `rack_space(units=1, standard="10in")` |
| `clear(a, parts)` | `a` overlaps none of `parts` (touching is fine) · `interferes(a, b)` is the opposite |
| `touches(a, b)` | they touch (within 0.01 mm) without overlapping |
| `insertable(item, into=[...], frm=Y)` | `item` slides straight out along +Y (it goes in from the back) without hitting anything |
| `retained(item, by=[...], play=1, directions=[X, -X, Y, -Y])` | `item` can't move more than `play` mm in each direction (default all six) |
| `play(item, by=[...], direction=Y, up_to=10)` | measurement: mm it moves before touching. `>= 0.05` for clearance, `<= 1` for rattle |
| `gap(a, b)` | measurement: shortest distance |
| `print_passes(parts, printer="prusa_mk4", max_bridge=16, skip=[])` | every part prints as modelled (z up): walls ≥ 0.8 mm, no knife edges, slopes ≥ 45° or reaching ≤ 5 mm, flat ledges ≤ 0.8 mm, bridges ≤ `max_bridge`, nothing floating, fits the bed |

- **Directions:** front is −Y and up is +Z, so `frm=Y` means from the back.
- **Combining:** `and` / `or`, or `all_of(...)` / `any_of(...)`. The failure message is kept.
- **Space that must stay empty** (plugs, air, fingers): a `box(...)` placed from `world_box(m.computer)`, then `clear(space, printed(m))`.
- **Fits** (dovetails, lids) can't be told from deliberate contact by shape alone, but they can by motion: `play(m.left, by=[m.right], direction=Y) >= 0.05`.

## 3. Workflow

1. **Ask, briefly**, only what you can't infer:
   - the real objects and their sizes (with sources);
   - where it goes;
   - how it's made (printer, material);
   - how it's assembled and taken apart;
   - what must stay reachable;
   - **tolerances**: how much play is fine, how far the material bridges, what the fasteners hold. Don't guess tighter ones.
   - **the interface**: the build function, its parameters, the member names (stand-ins, `joint_fasteners`).
2. **Write 5–15 requirements** (§4), each number with a source.
3. **Test them both ways.**
   - *Too loose:* would the laziest wrong design pass? A solid block, parts you can't assemble, a tray 3 mm short, an untested variant.
   - *Too tight:* would a different good design fail? Another joint, another way to hold the object. If so, rewrite it as the outcome.
4. **Show the person the `text` lines** and wait for approval.
5. **Design until `mortise test` passes.** Never edit an approved requirement to make it pass; stop and say which one is wrong and why.
6. **Report** pass/fail per requirement, then the manual checks: "Before you rely on it, please check: …".

## 4. Writing good requirements

- **Outcomes, not solutions:** "the computer can't slide out the back", not "has a rear bar" or "the bar is at least 150 mm wide".
- **Only the interface:** never import and read the design's own constants (`shelf.WALL_T`). That pins one design, and any other good design fails.
- **Testable or manual, never vague.** "Sturdy" becomes `retained(...)` plus `manual("Put 20 kg on it")`.
- **Cover what people forget:**
  - fit (`matches`, `inside`);
  - assembly order (`insertable`);
  - retention, including parts fixed **to each other** (`retained` with `joint_fasteners`);
  - service (cables, buttons, coming back out);
  - printing (`print_passes`);
  - every variant in `subject`.
- **Exceptions are visible:** `max_bridge=16` with a `why`, or `skip=["first_layer"]`.
- **Check them:** `mortise score shelf.req.py --mutants mutants.toml` measures how many broken copies they reject and how many good ones they wrongly reject.
