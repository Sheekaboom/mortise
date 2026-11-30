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
