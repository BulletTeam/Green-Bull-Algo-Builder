"""Actual normal 390px touch chart gesture acceptance, no source mock here."""
from playwright.sync_api import expect


def exercise_mobile_chart_pinch(page):
    if not page.url.startswith("https://127.0.0.1:"):
        raise ValueError("loopback browser fixture required")
    host=page.locator("#quantChartPlot")
    chart=host.locator(".gb-chart-plot")
    expect(chart).to_be_visible()
    chart.scroll_into_view_if_needed()
    original=page.evaluate("()=>({count:quantInstrumentChart.count,offset:quantInstrumentChart.offset,bars:quantInstrumentChart.bars.map(b=>[b.t,b.o,b.h,b.l,b.c]),identity:quantInstrumentChart.identity})")
    assert len(original["bars"])>60
    session=page.context.new_cdp_session(page)
    calls=[]
    def track(req):
        if any(path in req.url for path in ("/api/workspace/instrument/research","/api/workspace/research","/api/workspace/charts")):
            calls.append(req.url)
    page.on("request",track)
    def touch(kind,points):
        session.send("Input.dispatchTouchEvent",{"type":kind,"touchPoints":[{"id":n,"x":x,"y":y} for n,x,y in points]})
    try:
        host.get_by_role("button",name="+",exact=True).tap()
        page.wait_for_function("(n)=>quantInstrumentChart.count<n",arg=original["count"],timeout=10000)
        zoom=page.evaluate("()=>({count:quantInstrumentChart.count,offset:quantInstrumentChart.offset})")
        chart.scroll_into_view_if_needed()
        box=chart.bounding_box();x=box["x"];y=box["y"]+120
        touch("touchStart",[(0,x+45,y)])
        for dx in (20,40,70,100):touch("touchMove",[(0,x+45+dx,y)])
        touch("touchEnd",[])
        page.wait_for_function("()=>quantInstrumentChart.offset>0")
        pan=page.evaluate("()=>({count:quantInstrumentChart.count,offset:quantInstrumentChart.offset})")
        assert pan["count"]==zoom["count"]
        chart.scroll_into_view_if_needed()
        box=chart.bounding_box();x=box["x"]+box["width"]/2;y=box["y"]+120
        touch("touchStart",[(0,x-35,y),(1,x+35,y)])
        for gap in (45,60,80):touch("touchMove",[(0,x-gap,y),(1,x+gap,y)])
        page.wait_for_function("(n)=>quantInstrumentChart.count<n",arg=pan["count"],timeout=10000)
        touch("touchEnd",[(0,x-80,y)])
        partial=page.evaluate("()=>({offset:quantInstrumentChart.offset,held:quantInstrumentChart.touchPointers.size})")
        if partial["held"]==1:
            touch("touchMove",[(0,x-30,y)])
            assert page.evaluate("()=>quantInstrumentChart.offset")==partial["offset"]
        touch("touchEnd",[])
        out=page.evaluate("()=>({count:quantInstrumentChart.count,offset:quantInstrumentChart.offset})")
        assert out["count"]<pan["count"]
        # Reverse pinch zooms out on the same exact renderer/dataset.
        touch("touchStart",[(0,x-80,y),(1,x+80,y)])
        for gap in (65,50,35):touch("touchMove",[(0,x-gap,y),(1,x+gap,y)])
        page.wait_for_function("(n)=>quantInstrumentChart.count>n",arg=out["count"],timeout=10000)
        touch("touchEnd",[])
        final=page.evaluate("()=>({count:quantInstrumentChart.count,offset:quantInstrumentChart.offset,bars:quantInstrumentChart.bars.map(b=>[b.t,b.o,b.h,b.l,b.c]),identity:quantInstrumentChart.identity,held:quantInstrumentChart.touchPointers.size,pinch:quantInstrumentChart.pinch,drag:quantInstrumentChart.drag})")
        assert final["count"]>out["count"] and final["bars"]==original["bars"] and final["identity"]==original["identity"]
        assert final["held"]==0 and final["pinch"] is None and final["drag"] is None
        assert not calls,calls
        print("QUANT MOBILE TOUCH CHART PASS: button zoom, actual touch pan/pinch in and out, unchanged exact OHLC/source, gesture release, zero source requests",flush=True)
    finally:
        page.remove_listener("request",track)
        session.detach()
        # Restore the disposable fixture viewport for subsequent normal UI tests.
        page.evaluate("v=>{quantInstrumentChart.count=v.count;quantInstrumentChart.offset=v.offset;quantInstrumentChart.clamp();quantInstrumentChart.render();}",{"count":original["count"],"offset":original["offset"]})
