"""The workbench page (feature 001 task T05) in headless Chromium, against the built site.

Covers what T05 adapts from Tenon's viewer tests: the layouts and switching between them
(TOOL-044), building with Lite, the tier badge (WB-005), parameters and variant presets (WB-030,
WB-031), diagnostics with click-to-locate (WB-013, WB-020), auto-build, stale results and cancel
(WB-006, WB-024), share links and Tenon links (WB-097), and typing latency (TOOL-045).
"""
from __future__ import annotations

import base64
import json
import statistics

import pytest

DESKTOP = {"width": 1400, "height": 860}
PHONE = {"width": 390, "height": 844}


@pytest.fixture
def page_at(browser, site_url):
    contexts = []

    def open_page(viewport=DESKTOP, hash_="", clear=True):
        ctx = browser.new_context(viewport=viewport)
        contexts.append(ctx)
        page = ctx.new_page()
        page.errors = []
        page.requests = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        ctx.on("request", lambda r: page.requests.append(r.url))
        page.goto(site_url + "index.html" + hash_)
        page.wait_for_function("window.workbench && window.workbench.ready", timeout=90_000)
        return page

    yield open_page
    for c in contexts:
        c.close()


def built(page, since: int, timeout=90_000):
    page.wait_for_function(
        "(n) => window.workbench.state().loads > n && !/Building/.test(document.getElementById('status').textContent)",
        arg=since, timeout=timeout)


def loads(page) -> int:
    return page.evaluate("window.workbench.state().loads")


def first_build(page):
    page.wait_for_function("window.workbench.state().parts > 0 || window.workbench.state().diagnostics > 0",
                           timeout=90_000)


def part_bbox(page, name):
    return page.evaluate("(n) => window.workbench.scene.nodes.find(x => x.id === n).bbox", name)


def set_text(page, text):
    page.evaluate("(t) => { const ed = document.getElementById('editor'); ed.value = t; ed.dispatchEvent(new Event('input')); }", text)


def open_example(page, name):
    n = loads(page)
    page.select_option("#exampleSel", name)
    built(page, n)


def test_first_visit_builds_the_starter_bracket(page_at, site_url):
    page = page_at()
    first_build(page)
    st = page.evaluate("window.workbench.state()")
    assert st["parts"] == 1 and st["diagnostics"] == 0, st["status"]
    assert st["doc"] == "bracket.py"
    assert page.text_content("#modeBadge") == "Lite · preview"           # WB-005, always shown
    assert page.text_content("#edTier") == "Lite · preview"              # and next to Build
    assert page.is_visible("#edHl")                                     # WB-023 highlighting
    assert page.locator("#edHl .k").first.text_content() in ("import", "def")
    origin = site_url.rstrip("/")
    assert not [u for u in page.requests if not u.startswith((origin, "data:", "blob:"))]     # WB-096
    assert not page.errors


def test_parameters_rebuild_and_reset(page_at):
    page = page_at()
    first_build(page)
    assert page.input_value("#param-0") == "40"
    n = loads(page)
    page.fill("#param-0", "80")
    page.dispatch_event("#param-0", "change")
    built(page, n)
    b = part_bbox(page, "bracket")
    assert b["max"][0] - b["min"][0] == pytest.approx(80, abs=0.01)
    n = loads(page)
    page.click("#paramReset")
    built(page, n)
    b = part_bbox(page, "bracket")
    assert b["max"][0] - b["min"][0] == pytest.approx(40, abs=0.01)


def test_cradle_variants_from_its_requirements(page_at):
    page = page_at()
    first_build(page)
    open_example(page, "rack_1u_cradle (with requirements)")
    ws = page.evaluate("window.workbench.workspace()")
    assert [f["path"] for f in ws["files"]] == ["rack_1u_cradle.py", "rack_1u_cradle.req.py"]
    assert [f["role"] for f in ws["files"]] == ["main", "requirements"]
    labels = page.locator("#paramList button[data-v]").all_text_contents()
    assert labels == ["keystone='none'", "keystone='left'", "keystone='right'"]
    assert page.evaluate("window.workbench.state().parts") == 5            # keystone right: with the jack
    n = loads(page)
    page.click("#paramList button[data-v='0']")
    built(page, n)
    assert page.evaluate("window.workbench.state().parts") == 4            # no jack
    assert page.get_attribute("#paramList button[data-v='0']", "aria-pressed") == "true"
    n = loads(page)
    page.click("#paramList button[data-v='1']")
    built(page, n)
    assert part_bbox(page, "jack")["max"][0] < 0                            # the jack is on the left


def test_unsupported_call_names_the_line_and_locates_it(page_at):
    page = page_at()
    first_build(page)
    text = page.input_value("#editor")
    n = loads(page)
    set_text(page, text.replace('return {"bracket": bracket}', 'return {"bracket": bracket.edges("|Z").fillet(1)}'))
    built(page, n)
    line = text.split('return {"bracket": bracket}')[0].count("\n") + 1
    diag = page.inner_text("#diagList")
    assert "needs Full" in diag and "`fillet`" in diag and f"line {line}" in diag
    page.click("#diagList li[data-i='0']")
    assert page.evaluate("window.workbench.state().hlLine") == line


def test_auto_build_after_typing(page_at):
    page = page_at()
    first_build(page)
    n = loads(page)
    set_text(page, page.input_value("#editor").replace("width=40.0", "width=30.0"))
    built(page, n)                                   # no click: the pause triggered the build
    b = part_bbox(page, "bracket")
    assert b["max"][0] - b["min"][0] == pytest.approx(30, abs=0.01)


def test_escape_cancels_a_build_and_the_next_build_works(page_at):
    page = page_at()
    first_build(page)
    page.uncheck("#autoBuild")
    page.click("#btnBuild")
    page.keyboard.press("Escape")
    page.wait_for_function("/cancelled/.test(document.getElementById('status').textContent)", timeout=10_000)
    n = loads(page)
    page.click("#btnBuild")                         # a fresh worker; files come from the cache
    built(page, n)
    assert page.evaluate("window.workbench.state().parts") == 1
    page.check("#autoBuild")


def test_layouts_switch_live_and_keep_the_selection(page_at):
    page = page_at()
    first_build(page)
    page.evaluate("window.workbench.select('bracket')")
    assert page.is_visible("#rail") and not page.is_visible("#tabBar")
    page.set_viewport_size(PHONE)
    page.wait_for_function("document.body.dataset.tab !== undefined && getComputedStyle(document.getElementById('tabBar')).display !== 'none'")
    assert not page.is_visible("#rail")
    assert page.evaluate("window.workbench.state().selected") == "bracket"
    assert page.is_visible("#modeBadge")                                  # the tier stays in the header
    page.set_viewport_size(DESKTOP)
    page.wait_for_function("getComputedStyle(document.getElementById('tabBar')).display === 'none'")
    assert page.evaluate("window.workbench.state().selected") == "bracket"


def test_phone_error_badge_and_click_to_locate(page_at):
    page = page_at(PHONE)
    first_build(page)
    n = loads(page)
    set_text(page, page.input_value("#editor").replace("block = ", "block = 1/0 + ", 1)
             if "block = " in page.input_value("#editor") else page.input_value("#editor").replace("    wall = ", "    wall = 1 / 0\n    wall = ", 1))
    built(page, n)
    assert page.text_content("#badgeCode").strip() == "1"
    page.click("#tabInfo")
    page.click("#diagList li[data-i='0']")
    assert page.evaluate("document.body.dataset.tab") == "code"
    assert page.evaluate("window.workbench.state().hlLine") > 0


def test_share_link_round_trip(page_at, site_url):
    page = page_at()
    first_build(page)
    set_text(page, page.input_value("#editor").replace("width=40.0", "width=44.0"))
    page.click("#btnShare")
    url = page.evaluate("window.workbench.state().shareUrl")
    assert "#src=" in url
    other = page_at(hash_=url[url.index("#"):])
    first_build(other)
    assert "width=44.0" in other.input_value("#editor")


def test_tenon_share_links_open_a_notice(page_at):
    tenon = base64.urlsafe_b64encode(b"tenon 0.3;\n\nmain Block::new();\n").decode()
    page = page_at(hash_="#src=" + tenon)
    assert page.is_visible("#tenonNotice")
    assert page.get_attribute("#tenonNotice a", "href").startswith("https://tenoncad.netlify.app/#src=")
    first_build(page)
    assert "tenon 0.3" not in page.input_value("#editor")      # the Tenon text isn't loaded as Python


def test_typing_latency(page_at):
    """TOOL-045 (desktop): typing in a 1,000-line file paints within 50 ms at p95; CI fails at 3x."""
    page = page_at()
    first_build(page)
    page.uncheck("#autoBuild")
    lines = ["import cadquery as cq", "", ""] + [f"x{i} = cq.Workplane('XY').box({i % 9 + 1}, 2, 3)  # line {i}"
                                               for i in range(1000)]
    set_text(page, "\n".join(lines))
    page.focus("#editor")
    page.evaluate("() => { const ed = document.getElementById('editor'); ed.setSelectionRange(ed.value.length, ed.value.length); }")
    times = []
    for ch in "x_new = cq.Workplane('XY')":
        t = page.evaluate("""(c) => new Promise((resolve) => {
            const ed = document.getElementById('editor'), t0 = performance.now();
            ed.setRangeText(c, ed.selectionStart, ed.selectionEnd, 'end');
            ed.dispatchEvent(new InputEvent('input', {inputType: 'insertText', data: c}));
            requestAnimationFrame(() => requestAnimationFrame(() => resolve(performance.now() - t0)));
        })""", ch)
        times.append(t)
    p95 = statistics.quantiles(times, n=20)[18]
    print(f"\ntyping: p95 {p95:.1f} ms, median {statistics.median(times):.1f} ms")
    assert p95 <= 150, f"typing p95 {p95:.1f} ms (target 50 ms, CI fails at 150 ms)"
    page.check("#autoBuild")
    print(json.dumps({"typing_p95_ms": round(p95, 1)}))


# ---- operation overlays (T06; WB-035, LK-030), ported from Tenon's TOOL-046 tests -------------

PEG = '''import cadquery as cq


def peg():
    s = (cq.Workplane("XY").box(10, 10, 40)
         .translate((0, 0, 20))
         .rotate((0, 0, 20), (1, 0, 20), 90))
    return s


def build():
    a = peg()
    b = peg().translate((100, 0, 0))
    unused = cq.Workplane("XY").box(1, 1, 1)
    return {"a": a, "b": b}
'''


def build_text(page, text):
    n = loads(page)
    set_text(page, text)
    page.click("#btnBuild")
    built(page, n)


def ops(page):
    return page.evaluate("window.workbench.ops()")


def caret(page, line, col):
    page.evaluate("""([l, c]) => {
        const ed = document.getElementById('editor'), lines = ed.value.split('\\n');
        let off = 0; for (let i = 0; i < l - 1; i++) off += lines[i].length + 1;
        ed.focus(); ed.setSelectionRange(off + c - 1, off + c - 1);
        ed.dispatchEvent(new Event('select'));
    }""", [line, col])
    page.wait_for_timeout(120)
    return ops(page)


def orange(page):
    """Overlay pixels in the 'after' colour on the 2D overlay canvas."""
    return page.evaluate("""() => {
        window.workbench.renderNow();
        const c = document.getElementById('ov'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
        let n = 0; for (let i = 0; i < d.length; i += 16) if (d[i + 3] > 128 && d[i] > 200 && d[i + 1] > 100 && d[i + 1] < 180 && d[i + 2] < 60) n++;
        return n;
    }""")


def test_operation_overlays_follow_the_cursor(page_at):
    page = page_at()
    first_build(page)
    page.uncheck("#autoBuild")
    build_text(page, PEG)
    assert ops(page)["count"] == 8                                       # LK-030: every call that made a solid
    o = caret(page, 1, 1)
    assert o["focus"] is None and o["card"] is None                      # on no call: no overlay
    none = orange(page)
    o = caret(page, 6, 13)                                               # on `translate`
    assert o["focus"]["kinds"][0] == "move" and o["focus"]["uses"] == 2, o
    assert o["card"] == "Line 6 · move by 20mm in +Z · 2 instances", o["card"]
    assert orange(page) > none + 50                                      # the overlay is drawn
    o = caret(page, 7, 12)                                               # on `rotate`, in the same chain
    assert o["focus"]["kinds"][0] == "rotate"
    assert "rotate 90° about X through (0mm, 0mm, 20mm)" in o["card"], o["card"]
    o = caret(page, 5, 1)                                                # before any call: the smallest on the line
    assert o["focus"]["kinds"][0] == "box" and "box 10mm × 10mm × 40mm" in o["card"], o["card"]
    o = caret(page, 13, 17)                                              # build()'s own translate of b
    assert o["focus"]["uses"] == 1 and "move by 100mm in +X · 1 instance" in o["card"], o["card"]
    o = caret(page, 14, 35)
    assert "not part of the model shown" in o["card"], o["card"]

    caret(page, 7, 12)
    page.click("#tOps")                                                  # the Ops toggle
    o = ops(page)
    assert not o["visible"] and o["card"] is None and not o["show"]
    page.click("#tOps")
    assert ops(page)["visible"]

    page.evaluate("() => { const ed = document.getElementById('editor'); ed.focus(); ed.setSelectionRange(ed.value.length, ed.value.length); }")
    page.keyboard.type(" ")
    page.wait_for_timeout(80)
    o = ops(page)
    assert not o["visible"] and o["card"] is None                        # an edit hides them until the next build
    page.check("#autoBuild")


def test_operations_listed_for_the_selected_part(page_at):
    page = page_at()
    first_build(page)
    page.uncheck("#autoBuild")
    build_text(page, PEG)
    page.evaluate("window.workbench.select('b')")
    rows = page.locator("#selOps button[data-k]").all_text_contents()
    assert len(rows) == 4 and rows[0].startswith("box") and sum(r.startswith("move") for r in rows) == 2, rows
    page.click("#selOps button:has-text('rotate')")
    o = ops(page)
    assert o["focus"]["source"] == "list" and o["focus"]["kinds"][0] == "rotate" and o["visible"]
    assert page.evaluate("document.activeElement.tagName") != "TEXTAREA"  # without focusing the editor
    page.click("#selOps .oprow:has(button:has-text('rotate')) .link")
    assert page.evaluate("window.workbench.state().spanRange") == [7, 7]  # click-to-locate
    page.check("#autoBuild")


def test_hole_overlay_counts_every_point(page_at):
    page = page_at()
    first_build(page)                                                    # the starter bracket
    text = page.input_value("#editor")
    line = next(i for i, ln in enumerate(text.splitlines(), 1) if ".cboreHole(" in ln)
    col = text.splitlines()[line - 1].index("cboreHole") + 2
    o = caret(page, line, col)
    assert o["focus"]["kinds"] == ["hole"] * 4 and o["focus"]["uses"] == 4, o
    assert o["card"].startswith(f"Line {line} · hole ⌀4.5mm") and o["card"].endswith("4 instances"), o["card"]


def test_phone_operations_from_the_info_tab(page_at):
    page = page_at(PHONE)
    first_build(page)
    page.click("#tabCode")
    page.uncheck("#autoBuild") if page.is_visible("#autoBuild") else None
    build_text(page, PEG)
    page.evaluate("window.workbench.select('a')")
    page.click("#tabInfo")
    page.click("#selOps button:has-text('move')")
    page.wait_for_timeout(100)
    o = ops(page)
    assert o["visible"] and "move" in (o["card"] or "")
    assert page.evaluate("document.body.dataset.tab") == "view"         # shows it on the 3D tab
    assert page.evaluate("document.documentElement.scrollWidth") <= 392
    page.click("#btnMore")
    assert page.evaluate("!!document.getElementById('tOps').closest('#sheet')")   # Ops is in the menu
    page.click("#tOps")
    assert not ops(page)["visible"]
