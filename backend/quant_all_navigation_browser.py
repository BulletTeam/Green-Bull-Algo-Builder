"""Real responsive Quant menu navigation on the existing synthetic PG/TLS fixture.

This accepts an already-authenticated disposable browser page. It neither
opens a live service nor reads credentials, changes data or signs an APK.
Navigation scope only: visible destination, active link, contextual shortcuts,
no external browser requests and no uncaught JavaScript errors.
"""
from collections import Counter
from time import monotonic

from playwright.sync_api import expect


# Independent reviewed desk menu inventory, not derived from the rendered DOM.
QUANT_MENU = (
    ("home", "Home", "Dashboard"),
    ("scan", "Scan", "Scanner"),
    ("mchart", "Chart", "Advanced Charts"),
    ("intel", "Market", "Market Intelligence"),
    ("fund", "Fundamentals", "Fundamentals"),
    ("quant-labs", "Labs", "Research Workspace"),
    ("quant-analysis", "Analysis", "Instrument AI Analysis"),
    ("sai", "AI", "GB AI"),
    ("quant-builder", "Builder", "Strategy Builder"),
    ("res", "Results", "Backtest Results"),
    ("pre", "Library", "Strategy Library"),
    ("paper", "Paper", "Paper / Live"),
    ("pf", "Portfolio", "Portfolio"),
    ("pfa", "PortfolioAnalytics", "Portfolio Analytics"),
    ("alerts", "Alerts", "Alerts"),
    ("data", "Data", "Data Manager"),
    ("profile", "Profile", "Profile"),
    ("settings", "Settings", "Settings"),
)


def exercise_quant_all_navigation(page, origin, open_page, prior_errors):
    """Drive the normal mobile drawer via the established open-page helper."""
    assert origin.startswith("https://127.0.0.1:"), "Only a disposable loopback TLS fixture is allowed"
    assert not prior_errors, prior_errors
    assert page.url == origin + "/quant-lab"
    assert page.evaluate("() => matchMedia('(max-width:899px)').matches")
    expect(page.locator("#auth")).to_be_hidden()
    expect(page.locator("#menubtn")).to_be_visible()

    expected_ids = ["quantNav" + nav_id for _, nav_id, _ in QUANT_MENU]
    expected_labels = [label for _, _, label in QUANT_MENU]
    buttons = page.locator("#quantNav button")
    expect(buttons).to_have_count(18)
    assert buttons.evaluate_all("(xs) => xs.map(x => x.id)") == expected_ids
    # The Alerts button has a dynamic aria-hidden unread badge, and every
    # button has an aria-hidden icon. Neither is the navigational label.
    actual_labels = buttons.evaluate_all("""xs => xs.map(x => [...x.children]
      .filter(child => child.tagName === 'SPAN' && child.getAttribute('aria-hidden') !== 'true')
      .map(child => child.textContent.trim()))""")
    assert actual_labels == [[label] for label in expected_labels], actual_labels

    route_keys = [key for key, _, _ in QUANT_MENU]
    # Instrument Home is contextual, not one of the 18 menu destinations.
    all_sections = route_keys + ["stock"]
    allowed_shortcuts = set(all_sections)
    pending = Counter()
    external = []
    activity = monotonic()

    def on_request(request):
        nonlocal activity
        if request.url.startswith(origin + "/"):
            pending[(request.method, request.url)] += 1
            activity = monotonic()

    def on_done(request):
        nonlocal activity
        k = (request.method, request.url)
        if pending[k]:
            pending[k] -= 1
            if not pending[k]:
                del pending[k]
            activity = monotonic()

    def same_origin(route):
        if route.request.url.startswith(origin + "/"):
            route.continue_()
        else:
            # Only the browser fixture network is intercepted. The server
            # still executes its own already-authorized synthetic handlers.
            external.append(route.request.url)
            route.abort()

    def settle():
        # Bound the observation of asynchronous local navigation reads. Do
        # not silently skip unresolved network work or wait without a cap.
        deadline = monotonic() + 12
        while pending or monotonic() - activity < 0.20:
            if monotonic() >= deadline:
                raise AssertionError(f"Quant navigation fixture requests did not settle: {len(pending)}")
            page.wait_for_timeout(40)

    page.on("request", on_request)
    page.on("requestfinished", on_done)
    page.on("requestfailed", on_done)
    page.route("**/*", same_origin)
    seen = []
    try:
        for key, nav_id, label in QUANT_MENU:
            open_page(page, nav_id)
            expect(page.locator("#t-" + key)).to_be_visible(timeout=10000)
            expect(page.locator("#quantNav [aria-current='page']")).to_have_count(1)
            expect(page.locator("#quantNav" + nav_id)).to_have_attribute("aria-current", "page")
            assert page.locator("#drawer").is_visible() is False
            # Observe actual hidden panel state, not just the highlighted menu.
            states = page.evaluate("""ids => ids.map(id => {
              const el=document.getElementById('t-'+id);
              return [id,el === null ? null : el.hidden];
            })""", all_sections)
            assert states == [[value, value != key] for value in all_sections], states
            expect(page.locator("#gbQuickContext")).to_have_text(label)
            shortcuts = page.locator("#gbQuickTabs [data-quick-page]").evaluate_all(
                "(xs) => xs.map(x => x.dataset.quickPage)")
            assert 4 <= len(shortcuts) <= 5, (key, shortcuts)
            assert len(set(shortcuts)) == len(shortcuts), (key, shortcuts)
            assert key not in shortcuts and set(shortcuts) <= allowed_shortcuts, (key, shortcuts)
            settle()
            assert page.url == origin + "/quant-lab"
            assert not prior_errors, prior_errors
            assert not external, external
            seen.append(key)
            print(f"QUANT MENU NAVIGATION PASS: {key}", flush=True)
        assert seen == route_keys and len(seen) == 18
        print("ALL 18 QUANT MENU NAVIGATION PASS: actual authenticated 390px mobile drawer, unique active panels, contextual shortcuts, same-origin, zero JS page errors; synthetic fixture, navigation only", flush=True)
    finally:
        page.unroute("**/*", same_origin)
        page.remove_listener("request", on_request)
        page.remove_listener("requestfinished", on_done)
        page.remove_listener("requestfailed", on_done)
