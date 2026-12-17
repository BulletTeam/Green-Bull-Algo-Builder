"""Original decorative market-wall artwork. Nothing here is market data."""

from functools import lru_cache

CSS = r"""
#quantLabBackdrop {display:none}
body.quant-signed-in > #quantLabBackdrop {display:block;overflow:hidden;contain:strict}
/* Reuse the same motion layer on the sign-in screen, never as a chart widget. */
body.quant-auth-visible > #quantLabBackdrop {
 display:block;position:fixed;inset:0 0 auto;width:auto;height:100vh;height:100lvh;
 z-index:-1;pointer-events:none;overflow:hidden;contain:strict;
 transform:translateZ(0);background:#060d17 var(--qt-studio-photo) center / cover no-repeat;
 --gb-wall-crop:54%;--gb-wall-mobile:53%;--gb-wall-phase:-2.2s
}
body.quant-auth-visible > #quantLabBackdrop .gb-market-wall {opacity:.88}
body.quant-auth-visible > #quantLabBackdrop::after {
 background:radial-gradient(ellipse at 50% 36%,#04091030 0%,#04090f18 52%,#03070ccd 100%),
            linear-gradient(0deg,#03070de0,transparent 37%,#04090f44)
}
@media(max-width:700px) {
 body.quant-auth-visible > #quantLabBackdrop .gb-market-wall {opacity:.75;width:940px;left:53%}
}
#quantLabBackdrop .gb-market-wall {
 position:absolute;top:0;left:var(--gb-wall-crop,50%);width:max(125%,1080px);height:100%;
 transform:translateX(-50%);opacity:.64;pointer-events:none
}
#quantLabBackdrop::after {
 content:"";position:absolute;inset:0;pointer-events:none;
 background:linear-gradient(90deg,#050a10ba,#050a103d 44%,#050a1020 76%,#050a1070),
            linear-gradient(0deg,#03070993,transparent 54%,#04080c50)
}
.gb-market-wall .wall-incoming {
 opacity:.55;animation:gb-wall-print 12s linear infinite;
 animation-delay:calc(var(--gb-wall-phase,0s) + var(--gb-wall-tick,0s))
}
.gb-market-wall .wall-pulse {opacity:.5;animation:gb-wall-pulse 5s ease-in-out infinite;animation-delay:var(--gb-wall-phase,0s)}
@keyframes gb-wall-print {0%,12%{opacity:.09} 16%,78%{opacity:.86} 93%,100%{opacity:.09}}
@keyframes gb-wall-pulse {0%,100%{opacity:.25} 55%{opacity:.83}}
@media(max-width:700px){
 #quantLabBackdrop .gb-market-wall {width:940px;opacity:.49;left:var(--gb-wall-mobile,51%)}
 #quantLabBackdrop::after {background:linear-gradient(90deg,#04090d77,#050c1233,#050a1059),
                                      linear-gradient(0deg,#03070986,transparent 40%)}
}
@media(prefers-reduced-motion:reduce) {
 .gb-market-wall :is(.wall-incoming,.wall-pulse) {animation:none}
 .gb-market-wall .wall-incoming {opacity:.66}
}
@media(forced-colors:active), print {body:is(.quant-signed-in,.quant-auth-visible) > #quantLabBackdrop {display:none!important}}
"""

# Width, position and timing do not depend on data, the actual viewport scroll,
# or the selected trading session. Only the peaceful artwork framing changes.
_PAGE_SCENES = {
    "home": (51,49,0), "scan": (40,45,1), "mchart": (53,50,2),
    "intel": (43,43,3), "fund": (47,44,4), "stock": (55,47,5),
    "quant-labs": (56,53,6), "quant-analysis": (60,57,7), "sai": (58,55,8),
    "quant-builder": (57,54,9), "res": (62,58,10), "pre": (59,56,11),
    "paper": (52,48,12), "pf": (46,46,13), "pfa": (42,42,14),
    "alerts": (45,52,15), "data": (49,51,16), "profile": (44,47,17), "settings": (48,50,18),
}
CSS += "".join(
    f':root[data-quant-page="{page}"]{{--gb-wall-crop:{crop}%;--gb-wall-mobile:{mobile}%;--gb-wall-phase:{-phase*.55:.2f}s}}'
    for page, (crop, mobile, phase) in _PAGE_SCENES.items()
)
CSS += "".join(f'.gb-market-wall .wall-t{i}{{--gb-wall-tick:{i*.67:.2f}s}}' for i in range(7))

_SERIES = (190,207,194,172,169,139,153,167,142,118,107,126,156,143,171,192,
           220,206,174,153,166,142,122,114,145,164,152,131,106,117,145,159,
           176,160,132,121,94,81,106,88,112,99,73,94,71,59,83,69)


def _panel(x, y, scale, angle, title, offset):
    """Build a full monitor: graticule, indicators, tape, candles and volume."""
    closes = (_SERIES[offset:] + _SERIES[:offset]) if offset else _SERIES
    plot = []
    bars = []
    tape = []
    averages = {5: [], 11: []}
    for i, close in enumerate(closes):
        xx = 32+15*i
        opening = closes[i-1] if i else close+8
        top, bottom = sorted((opening,close))
        colour = "#62edc2" if close < opening else "#ff766e"
        tail = 7+int(abs(opening-close)*.35)
        volume = 11+((i*29+offset*7)%40)+int(abs(opening-close)*.38)
        style = f' class="wall-incoming wall-t{i-41}"' if i >= 41 else ""
        bars.append(f'<g{style} fill="{colour}"><path d="M{xx} {top-tail}V{bottom+tail}" stroke="{colour}" stroke-width="1.4"/>'
                    f'<rect x="{xx-3.5}" y="{top}" width="7" height="{max(2,bottom-top)}" rx=".9"/>'
                    f'<rect x="{xx-4}" y="{327-volume}" width="8" height="{volume}" rx="1" fill="#51bce9" opacity=".60"/></g>')
        for window, points in averages.items():
            if i >= window-1:
                points.append(f'{xx},{sum(closes[i-window+1:i+1])/window:.1f}')
    for i in range(19):
        yy=43+15*i
        key = "#55d7bc" if i%3!=1 else "#f68b80"
        tape.append(f'<rect x="766" y="{yy}" width="{20+(i*23%34)}" height="3" rx="1" fill="{key}" opacity=".61"/>'
                    f'<rect x="827" y="{yy}" width="{13+(i*7%16)}" height="3" rx="1" fill="#7799a8" opacity=".38"/>')
    for steps, colour in ((5,"#6ac7f6"),(11,"#c192e5")):
        p=averages[steps]
        plot.append(f'<polyline points="{" ".join(p[:-7])}" stroke="{colour}" stroke-width="2" opacity=".70" fill="none"/>')
        plot.extend(f'<path class="wall-incoming wall-t{j}" d="M{a}L{b}" stroke="{colour}" stroke-width="2.1" fill="none"/>'
                    for j,(a,b) in enumerate(zip(p[-8:-1],p[-7:])))
    return (
        f'<g transform="translate({x} {y}) rotate({angle}) scale({scale})">'
        '<rect x="-8" y="-8" width="890" height="366" rx="12" fill="#010408" fill-opacity=".78"/>'
        '<rect width="874" height="350" rx="9" fill="#0a1928" stroke="#47788f" stroke-opacity=".78"/>'
        '<rect x="18" y="34" width="730" height="297" rx="3" fill="url(#gb-wall-grid)" stroke="#355b6c"/>'
        '<path d="M18 251H748M756 33V331" stroke="#416e84" stroke-opacity=".73"/>'
        '<rect x="19" y="14" width="6" height="6" rx="2" fill="#62e3c6"/>'
        f'<text x="36" y="22" fill="#a0bdcc" font-family="monospace" font-size="11" letter-spacing="2">{title}</text>'
        '<text x="760" y="22" fill="#6baabe" font-family="monospace" font-size="10" letter-spacing="1.1">MONITOR</text>'
        '<g transform="translate(0 3)">' + "".join(plot) + "".join(bars) + "</g>" + "".join(tape)
        + '<g class="wall-pulse"><circle cx="736" cy="' + str(closes[-1]+3)
        + '" r="19" fill="url(#gb-wall-ping)"/><circle cx="736" cy="' + str(closes[-1]+3)
        + '" r="3.2" fill="#a1edff"/></g></g>'
    )


@lru_cache(maxsize=1)
def backdrop_html():
    return (
        '<div id="quantLabBackdrop" aria-hidden="true">'
        '<svg class="gb-market-wall" viewBox="0 0 1440 900" preserveAspectRatio="xMidYMid slice" focusable="false">'
        '<defs><pattern id="gb-wall-grid" width="36" height="24" patternUnits="userSpaceOnUse">'
        '<path d="M36 0H0V24" fill="none" stroke="#5689a3" stroke-opacity=".20"/></pattern>'
        '<radialGradient id="gb-wall-ping"><stop stop-color="#6bcfff" stop-opacity=".8"/>'
        '<stop offset="1" stop-color="#6bcfff" stop-opacity="0"/></radialGradient>'
        '<radialGradient id="gb-wall-sky" cx="66%" cy="39%" r="74%"><stop stop-color="#103554" stop-opacity=".8"/>'
        '<stop offset="1" stop-color="#03080e" stop-opacity=".7"/></radialGradient></defs>'
        '<rect width="1440" height="900" fill="url(#gb-wall-sky)"/>'
        + _panel(654,-3,.84,6,"MARKET STRUCTURE",10)
        + _panel(-116,227,.79,-15,"ORDER FLOW",22)
        + _panel(737,606,.74,8,"PARTICIPATION",14)
        + _panel(323,226,1.13,-5,"QUANT RESEARCH",0)
        + '</svg></div>'
    )
