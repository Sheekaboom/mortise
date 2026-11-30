"""The Lite tier in a real browser (feature 001 T04; WB-001, WB-006, WB-012, WB-096).

Serves the built site (python scripts/build_site.py), opens lite-test.html in headless Chromium, and
checks that the worker builds the rack cradle with the same members as the native Lite kernel, that
mesh buffers arrive as typed arrays, and that the page fetches nothing from another origin.
Skipped when the site hasn't been built or no browser is available (fixtures in conftest.py).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _native(keystone: str) -> dict:
    from mortise.lite import _runner
    text = (ROOT / "examples" / "rack_cradle" / "rack_1u_cradle.py").read_text()
    return _runner.build({"rack_1u_cradle.py": text}, "rack_1u_cradle.py", "rack_mount", {"keystone": keystone})


def test_builds_the_cradle_in_the_browser(site_url, browser):
    context = browser.new_context()
    requests: list[str] = []
    context.on("request", lambda r: requests.append(r.url))
    page = context.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(site_url + "lite-test.html")
    page.wait_for_function("window.__lite && (window.__lite.results.length > 0 || window.__lite.error)",
                           timeout=120_000)
    lite = page.evaluate("""() => {
        const r = window.__lite.results[0];
        return {error: window.__lite.error || null, timings: window.__lite.timings,
                wallMs: r && r.wallMs, ms: r && r.result.ms, diagnostics: r && r.result.diagnostics,
                members: r && r.result.members.map(m => ({name: m.name, volume: m.volume, bbox: m.bbox,
                    face_count: m.face_count, types: [m.positions.constructor.name, m.indices.constructor.name,
                    m.faces.constructor.name], triangles: m.indices.length / 3, faces_len: m.faces.length}))};
    }""")
    assert lite["error"] is None and not errors, (lite["error"], errors)
    assert lite["diagnostics"] == []
    native = _native("right")
    assert [m["name"] for m in lite["members"]] == [m["name"] for m in native["members"]]
    for b, n in zip(lite["members"], native["members"]):
        assert b["types"] == ["Float32Array", "Uint32Array", "Uint32Array"]
        assert b["faces_len"] == b["triangles"]
        assert b["face_count"] == n["face_count"], b["name"]
        assert b["volume"] == pytest.approx(n["volume"], rel=1e-5), b["name"]
        assert all(abs(x - y) < 1e-3 for x, y in zip(b["bbox"], n["bbox"])), b["name"]

    # a rebuild of another variant, timed
    page.select_option("#variant", "left")
    page.click("#build")
    page.wait_for_function("window.__lite.results.length > 1", timeout=60_000)
    rebuild = page.evaluate("window.__lite.results[1].wallMs")

    origin = site_url.rstrip("/")
    foreign = [u for u in requests if not u.startswith(origin) and not u.startswith(("data:", "blob:"))]
    assert not foreign, f"requests to other origins: {foreign}"

    report = {"ready_ms": lite["timings"].get("readyMs"), "first_build_ms": lite["timings"].get("firstBuildMs"),
              "build_wall_ms": lite["wallMs"], "python_ms": lite["ms"], "rebuild_wall_ms": rebuild,
              "requests": len(requests)}
    print("\nbrowser timings:", json.dumps(report))
    out = os.environ.get("LITE_BROWSER_REPORT")
    if out:
        Path(out).write_text(json.dumps(report, indent=2))
    context.close()
