# mortise stock card (for AI agents)

`mortise.stock` builds designs from things you can buy (lumber, sheet goods, steel, aluminium) and prints the cut list. Members are ordinary shapes to mortise: return them from `build()` and every check works on them.

## 1. Members

```python
from mortise.stock import lumber, panel, stock, section, cutlist, Stock, inch, ft

s = section("2x4")                         # ACTUAL size: s.thickness 38.1, s.width 88.9 (mm)
leg = lumber("2x4", 30 * inch, label="Leg")            # board, length along X, centred
top = panel("plywood_3/4", x=48 * inch, y=24 * inch, grain="x", label="Top")
rail = stock("square_tube_1x1x0.065", 600, label="Rail")   # any linear stock
```

- **Always use actual sizes from `section(id)`**; never type 1.5 or 3.5. Nominal ids are only names. Units are mm; `inch`, `ft` and `length("9-15/16in")` convert.
- **Frame:** length along X (`start` end at −X, `end` at +X), width along Y (`front` −Y, `back` +Y), thickness along Z (`bottom`, `top`).
- **Ids:** US lumber `1x2`…`2x12`, `4x4`, `6x6`; EU `CLS_38x89`, `C24_47x100`, `PSE_18x94`; sheets `plywood_1/2`, `plywood_3/4`, `mdf_3/4`, `osb_7/16`, `baltic_birch_18mm`, `plywood_18mm`; steel `square_tube_1x1x0.065`, `rect_tube_2x1x0.083`, `round_tube_1x0.065`, `pipe_sch40_1`, `angle_1.5x1.5x0.125`, `channel_C3x4.1`, `flat_bar_1x0.25`, `round_bar_0.5`, `SHS_40x40x3`, `RHS_60x40x3`, `L_40x40x4`, `FL_40x5`; aluminium `al_square_tube_1x1x0.125`, `al_angle_1x1x0.125`, `al_flat_bar_1x0.125`, `tslot_2020`, `tslot_4040`, `tslot_1010`. List them: `catalog_ids("steel")`. Missing one: `custom("oak_4/4x6", width=5.5*inch, thickness=13/16*inch)`.

## 2. Shop operations (in the member's own frame; each is recorded in the cut list)

| Call | Does |
|---|---|
| `m.miter(end, angle, across="width", long_side="+")` | angled end cut; `end` "start"/"end"; `angle` from square (45 = frame corner); `long_side` keeps full length on +Y (or +Z for `across="thickness"`) |
| `m.bevel(end, angle)` | miter across the thickness |
| `m.notch(at, width, depth, face="top")` / `m.dado(...)` | notch or groove right across `face`; `at` = mm from the start end to its near side |
| `m.rabbet(edge, width, depth)` | step along the whole length; `edge` "front_top", "back_bottom", … |
| `m.drill(at, d, face="top", across=0, depth="through")` | hole into `face`, `at` from start, `across` off the face's centre line |
| `m.rip(width)` · `m.cut_to(length)` | narrower board (centred) · new length |

## 3. Placing (world: Z up, front −Y)

```python
post = lumber("2x4", 600).orient(length="Z", width="Y")        # stand up, 3.5in face to the sides
post = post.place(bottom=0, left=-150, front=-200)               # by world bounds, mm
rail = lumber("2x4", 300).orient(length="X", width="Z").place(bottom=post.box.top, left=post.box.right)
```

- `orient(length=, width=, thickness=)`: one key turns the least; two fix it. Directions `"X"`, `"-Y"`, `"Z"`.
- `place(...)`: one key per axis from `left/right/x`, `front/back/y`, `bottom/top/z`. Read other members' bounds with `.box.left … .box.top`, `.box.x/.y/.z` (centres). Also `move(x, y, z)`, `rotate("Z", 30)`.
- Every method returns a new member: place one template many times.

## 4. Cut lists

```python
cl = cutlist(build(), kerf=1/8 * inch, trim=0.5 * inch, buy=[Stock("2x4", 8 * ft, price=4.98)])
cl.markdown(); cl.csv(); cl.plan_csv(); cl.json(); cl.svg()
```

- Optional in the design file: `CUTLIST = {"kerf": ..., "buy": [...], "trim": ...}`; `mortise cutlist design.py` uses it. CLI: `-p name=value`, `--buy 2x4=8ft,10ft:4.98`, `--format md|csv|plan-csv|json|svg`, `-o FILE`. Exit 2 if a part is longer than any stock bought.
- `optimize="min_waste"` (default), `"min_count"`, `"min_cost"`, `"none"`. Sheets pack in guillotine shelves; `grain="any"` lets a panel turn.
- **In requirements:** `cutlist(m, buy=[...]).count("2x4") <= 2`, `cutlist(m).waste <= 0.3`, `cutlist(m).fits()`. `m` is the variant; the cut list reads what `build()` returned.

## 5. Assembly instructions

`mortise instructions design.py -o build.pdf` (or `.html`) draws one page per step: earlier parts pale, new parts in colour with their cut-list letters, a parts box, the screws, and an arrow when a part must slide in sideways. Give the order in the design file; without `steps` (or with `--auto`) parts are added lowest first, in groups of the same part, each once it touches what is built.

```python
INSTRUCTIONS = {"skip": ["gear"], "names": {"left_rail": "Rack rail"}, "fastener": "#8 x 2-1/2in wood screw",
                "per_joint": 2, "steps": [("Build the left side", ["front_left", "left_low"]),
                ("Add the rails", ["left_rail"], {"fastener": "#10 x 1in screw", "screw_to": ["front_left"]})]}
```

Each new part must slide into place along ±X, ±Y or ±Z past what is built (exact `insertable`); if not, the page and the exit code (2) say so. A joint is a face-to-face contact at least 1 mm across both ways.

## 6. Limits

Sections are nominal geometry: sharp-cornered lumber and tube, uniform channel flanges, simplified T-slot. Lengths listed per stock are typical retail lengths, not your yard's: give `buy=`. Prices are never guessed.
