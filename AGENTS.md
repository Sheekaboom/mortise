# Instructions for AI coding agents

1. **Checks are exact or say so.** Every geometry check works on OpenCascade B-rep. Anything approximate gets its tolerance in the docstring and the card: curved faces are swept as triangles to 0.01 mm, and motion distances are found to 0.005 mm.
2. **A requirement that errors is unverified, never a pass.** Keep it that way.
3. **Messages say what, where and how much,** e.g. "blocked by `left` after 2.5 mm, moving +Y (out the back)". Agents and people fix designs from them.
4. **Tests:** run `python -m pytest -q` (fast, small shapes) and `mortise test examples/rack_cradle` (must exit 0) before a PR. If you change a check, rerun the scoring and keep the README's numbers true: `mortise score examples/rack_cradle/rack_1u_cradle.req.py --mutants examples/rack_cradle/mutants.toml`.
5. **Keep the card short:** `docs/requirements-card.md` is what models read. Add to it only what changes what they write.
6. **Never run `--approve` or `--record`;** a person does.
