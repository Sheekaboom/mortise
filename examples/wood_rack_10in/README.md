# 10-inch rack frame in 2x4s

A 6U (by default) 10-inch rack frame cut from two 8 ft 2x4s, built around a pair of flanged steel rack rails (Gator Rackworks GRW-RACKRAIL style: 1-1/2 in flange, 0.6 in face, 10-32 tapped). Ported from Tenon's `examples/wood-10in-rack-6u.tenon` to CadQuery with `mortise.stock`.

![The frame, rails and a stand-in for 6U of gear](wood_rack_10in.png)

```sh
mortise cutlist examples/wood_rack_10in/wood_rack_10in.py                 # cut list (markdown)
mortise cutlist examples/wood_rack_10in/wood_rack_10in.py -p rack_units=8 # another size
mortise test examples/wood_rack_10in                                      # requirements, 4 variants
mortise instructions examples/wood_rack_10in/wood_rack_10in.py -o rack.pdf  # step-by-step build pages
```

- [cutlist.md](cutlist.md): parts, cutting plan, shopping list, totals.
- [cutlist.csv](cutlist.csv) and [cutting-plan.csv](cutting-plan.csv): the same, for a spreadsheet.
- [cutting-plan.svg](cutting-plan.svg): every board, with each part where it's cut.
- [wood_rack_10in-instructions.pdf](wood_rack_10in-instructions.pdf): parts page and 5 build steps.

## Build notes

- **Measure the rails first (R10).** Retailer listings disagree; set `hole_offset` (hole centre to the flange's outer surface) from the real rail. Everything else follows from it and the 236.5 mm hole spacing.
- **Square the factory end** of each board before the first cut; the plan leaves 1/2 in for it.
- With these rails the clear opening between the rail faces is about 221.8 mm (8.73 in), a little under the EIA 222.25 mm. R1 checks that 8.7 in wide gear still slides in.
- Butt joints with screws alone can rack (R11, manual). If it leans, add a diagonal brace or a plywood back.
