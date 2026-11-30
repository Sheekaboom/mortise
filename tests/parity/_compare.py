"""Comparing a CadQuery result with a Lite one, as LK-040 says (shared by the parity tests)."""
from __future__ import annotations

TOL = 0.02          # lite_tolerance (LK-012)


def members(result, mod) -> dict:
    """{member: shape} from a Workplane, a shape, a list or a dict of them (a design's members)."""
    if isinstance(result, dict):
        out = {}
        for k, v in result.items():
            out.update({f"{k}{n}": s for n, s in members(v, mod).items()})
        return out
    if isinstance(result, (list, tuple)):
        out = {}
        for i, v in enumerate(result):
            out.update({f"[{i}]{n}": s for n, s in members(v, mod).items()})
        return out
    if isinstance(result, mod.Workplane):
        vals = [v for v in result.vals() if isinstance(v, mod.Shape)]
    else:
        vals = [result]
    if not vals:
        raise AssertionError("no solid in the result")
    if len(vals) == 1:
        return {"": vals[0]}
    return {f"[{i}]": v for i, v in enumerate(vals)}


def curved(shape) -> bool:
    return any(f.geomType() != "PLANE" for f in shape.Faces())


def differences(exact: dict, approx: dict, where: str) -> list[str]:
    """What differs beyond LK-040's tolerances; empty when the results agree."""
    out = []
    if exact.keys() != approx.keys():
        return [f"{where}: members differ: CadQuery {sorted(exact)}, Lite {sorted(approx)}"]
    for key, e in exact.items():
        a = approx[key]
        w = f"{where}{key}"
        eb, ab = e.BoundingBox(), a.BoundingBox()
        for side in ("xmin", "ymin", "zmin", "xmax", "ymax", "zmax"):
            d = abs(getattr(eb, side) - getattr(ab, side))
            if d > 2 * TOL:
                out.append(f"{w}: bounding box {side} differs by {d:.4f} mm "
                           f"(CadQuery {getattr(eb, side):.4f}, Lite {getattr(ab, side):.4f})")
        ev, av = e.Volume(), a.Volume()
        if abs(ev) < 1e-12:
            if abs(av) > 1e-9:
                out.append(f"{w}: CadQuery volume is 0, Lite {av:.4f}")
        else:
            rel = abs(ev - av) / abs(ev)
            limit = 0.005 if curved(e) else 1e-6
            if rel > limit:
                out.append(f"{w}: volume differs by {rel:.3%} (CadQuery {ev:.4f}, Lite {av:.4f}, "
                           f"limit {limit:.4%})")
        if len(e.Solids()) != len(a.Solids()):
            out.append(f"{w}: {len(e.Solids())} solids in CadQuery, {len(a.Solids())} in Lite")
        if abs(ev) > 1e-12:
            ec, ac = e.Center(), a.Center()
            d = ((ec.x - ac.x) ** 2 + (ec.y - ac.y) ** 2 + (ec.z - ac.z) ** 2) ** 0.5
            if d > 2 * TOL:
                out.append(f"{w}: centre of mass differs by {d:.4f} mm")
    return out
