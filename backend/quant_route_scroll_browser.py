"""Normal 390px mobile menu route scroll and owner-switch witness."""
from playwright.sync_api import expect
from time import monotonic


def wait_scroll(page,target,timeout=5):
    """Host-side bounded polling; do not ask CSP-restricted page to eval a string."""
    deadline=monotonic()+timeout
    while True:
        actual=page.evaluate("() => window.scrollY")
        if abs(actual-target)<=2:return
        if monotonic()>=deadline:raise AssertionError(f"Expected scroll {target}, observed {actual}")
        page.wait_for_timeout(40)


def exercise_quant_route_scroll(browser,origin,open_page):
    with browser.new_context(ignore_https_errors=True,viewport={'width':390,'height':844},is_mobile=True,has_touch=True) as ctx:
        p=ctx.new_page();errors=[];p.on('pageerror',lambda e:errors.append(str(e)))
        p.goto(origin+'/quant-lab')
        def sign_in(name):
            p.locator('#login').get_by_label('Username').fill(name)
            p.locator('#login').get_by_label('Password').fill('ci-fixture-password-123')
            p.locator('#login').get_by_role('button',name='Sign in',exact=True).click()
            expect(p.locator('#dinfo')).to_contain_text(name)
        sign_in('alice')
        open_page(p,'Profile')
        expect(p.locator('#t-profile')).to_be_visible()
        expect(p.locator('#quantBrokerRows [data-broker-slot]')).to_have_count(6)
        assert p.evaluate('document.documentElement.scrollHeight-innerHeight')>350
        p.evaluate('window.scrollTo(0,340)')
        wait_scroll(p,340)
        open_page(p,'Home')
        expect(p.locator('#t-home')).to_be_visible()
        wait_scroll(p,0)
        open_page(p,'Profile')
        expect(p.locator('#t-profile')).to_be_visible()
        wait_scroll(p,340)
        # Same browser, same authenticated owner, updated local scroll replaces old.
        p.evaluate('window.scrollTo(0,180)')
        wait_scroll(p,180)
        open_page(p,'Home');open_page(p,'Profile')
        wait_scroll(p,180)
        p.locator('#quantSignOut').click()
        expect(p.locator('#auth')).to_be_visible()
        sign_in('bob');open_page(p,'Profile')
        expect(p.locator('#quantBrokerRows [data-broker-slot]')).to_have_count(6)
        p.wait_for_timeout(1400) # maximum bounded restore window must not replay Alice's scroll
        assert p.evaluate('window.scrollY')<3
        assert not errors,errors
        print('QUANT ROUTE SCROLL PASS: actual mobile normal menu same-owner 340→180 restoration; logout and other owner resets; zero JS errors',flush=True)
        from quant_all_navigation_browser import exercise_quant_all_navigation
        exercise_quant_all_navigation(p,origin,open_page,errors)
