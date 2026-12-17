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
body.quant-auth-visible > #quantLabBackdrop .gb-market-wall {opacity:.78}
body.quant-auth-visible > #quantLabBackdrop :is(.wall-panel-1,.wall-panel-2,.wall-panel-3){opacity:.24}
body.quant-auth-visible > #quantLabBackdrop .wall-panel-4{transform:translate(514px,210px) rotate(-4deg) scale(1.10)}
body.quant-auth-visible > #quantLabBackdrop .wall-panel-2{transform:translate(-136px,130px) rotate(-7deg) scale(.73)}

body.quant-auth-visible > #quantLabBackdrop::after {
 background:linear-gradient(90deg,#04090fc2,#050d1550 40%,#04090f00 72%,#04090f60),
            linear-gradient(0deg,#03070de0,transparent 34%,#04090f33)
}
@media(max-width:700px) {
 body.quant-auth-visible > #quantLabBackdrop .gb-market-wall {opacity:.64;width:940px;left:62%}
 body.quant-auth-visible > #quantLabBackdrop .wall-panel-4{transform:translate(312px,204px) rotate(-3deg) scale(1.10)}
 body.quant-auth-visible > #quantLabBackdrop::after{
  background:linear-gradient(0deg,#03070dd4,transparent 48%,#04090f24)
 }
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
.gb-market-wall .wall-belt {
 animation:gb-wall-flow var(--gb-wall-speed,34s) linear infinite;
 animation-delay:calc(var(--gb-wall-phase,0s) + var(--gb-wall-offset,0s))
}
.gb-market-wall .wall-panel-1 {--gb-wall-speed:42s;--gb-wall-offset:-13s}
.gb-market-wall .wall-panel-2 {--gb-wall-speed:46s;--gb-wall-offset:-21s}
.gb-market-wall .wall-panel-3 {--gb-wall-speed:39s;--gb-wall-offset:-11s}
.gb-market-wall .wall-panel-4 {--gb-wall-speed:32s;--gb-wall-offset:-4s}
.gb-market-wall .wall-pulse {opacity:.5;animation:gb-wall-pulse 5s ease-in-out infinite;animation-delay:var(--gb-wall-phase,0s)}
@keyframes gb-wall-flow {from{transform:translateX(0)}to{transform:translateX(-720px)}}
@keyframes gb-wall-pulse {0%,100%{opacity:.25} 55%{opacity:.83}}
@media(max-width:700px){
 #quantLabBackdrop .gb-market-wall {width:940px;opacity:.49;left:var(--gb-wall-mobile,51%)}
 #quantLabBackdrop::after {background:linear-gradient(90deg,#04090d77,#050c1233,#050a1059),
                                      linear-gradient(0deg,#03070986,transparent 40%)}
}
/* Pause ambient movement during a drag/fling/toolbar resize. No geometry changes. */
#quantLabBackdrop[data-motion-paused] :is(.wall-belt,.wall-pulse){animation-play-state:paused}
@media(max-width:700px){
 #quantLabBackdrop :is(.wall-panel-1,.wall-panel-2) :is(.wall-belt,.wall-pulse){animation:none}
}
@media(prefers-reduced-motion:reduce) {
 .gb-market-wall :is(.wall-belt,.wall-pulse) {animation:none}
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

_SERIES = (190,207,194,172,169,139,153,167,142,118,107,126,156,143,171,192,
           220,206,174,153,166,142,122,114,145,164,152,131,106,117,145,159,
           176,160,132,121,94,81,106,88,112,99,73,94,71,59,83,69)


def _panel(panel, x, y, scale, angle, title, offset):
    """A fixed monitor with a seamless strip of candles, indicators and volume."""
    closes = _SERIES[offset:] + _SERIES[:offset]
    bars = []
    tape = []
    averages = []
    for i, close in enumerate(closes):
        xx = 7+15*i
        opening = closes[i-1]
        top, bottom = sorted((opening, close))
        colour = "#62edc2" if close < opening else "#ff766e"
        tail = 7+int(abs(opening-close)*.35)
        volume = 11+((i*29+offset*7)%40)+int(abs(opening-close)*.38)
        bars.append(f'<g fill="{colour}"><path d="M{xx} {top-tail}V{bottom+tail}" stroke="{colour}" stroke-width="1.4"/>'
                    f'<rect x="{xx-3.5}" y="{top}" width="7" height="{max(2,bottom-top)}" rx=".9"/>'
                    f'<rect x="{xx-4}" y="{327-volume}" width="8" height="{volume}" rx="1" fill="#51bce9" opacity=".60"/></g>')
    for period, colour in ((5,"#6ac7f6"),(11,"#c192e5")):
        points = " ".join(
            f"{7+15*i},{sum(closes[(i-j)%len(closes)] for j in range(period))/period:.1f}"
            for i in range(-1,len(closes)+1)
        )
        averages.append(f'<polyline points="{points}" stroke="{colour}" stroke-width="2" opacity=".70" fill="none"/>')
    for i in range(19):
        yy=43+15*i
        colour="#55d7bc" if i%3!=1 else "#f68b80"
        tape.append(f'<rect x="766" y="{yy}" width="{20+(i*23%34)}" height="3" rx="1" fill="{colour}" opacity=".61"/>'
                    f'<rect x="827" y="{yy}" width="{13+(i*7%16)}" height="3" rx="1" fill="#7799a8" opacity=".38"/>')
    tile=f'gb-wall-tile-{panel}'
    return (
        f'<g class="wall-panel-{panel}" transform="translate({x} {y}) rotate({angle}) scale({scale})">'
        '<rect x="-8" y="-8" width="890" height="366" rx="12" fill="#010408" fill-opacity=".78"/>'
        '<rect width="874" height="350" rx="9" fill="#0a1928" stroke="#47788f" stroke-opacity=".78"/>'
        '<rect x="18" y="34" width="730" height="297" rx="3" fill="url(#gb-wall-grid)" stroke="#355b6c"/>'
        '<path d="M18 251H748M756 33V331" stroke="#416e84" stroke-opacity=".73"/>'
        '<rect x="19" y="14" width="6" height="6" rx="2" fill="#62e3c6"/>'
        f'<text x="36" y="22" fill="#a0bdcc" font-family="monospace" font-size="11" letter-spacing="2">{title}</text>'
        '<text x="760" y="22" fill="#6baabe" font-family="monospace" font-size="10" letter-spacing="1.1">MONITOR</text>'
        f'<defs><g id="{tile}">' + "".join(averages+bars) + '</g></defs>'
        '<g clip-path="url(#gb-wall-clip)"><g transform="translate(18 3)"><g class="wall-belt">'
        + "".join(f'<use href="#{tile}" x="{720*i}"/>' for i in range(3))
        + '</g></g></g>' + "".join(tape)
        + '<g class="wall-pulse"><circle cx="20" cy="17" r="18" fill="url(#gb-wall-ping)"/>'
        '<circle cx="22" cy="17" r="2.7" fill="#a1edff"/></g></g>'
    )


@lru_cache(maxsize=1)
def backdrop_html():
    return (
        '<div id="quantLabBackdrop" aria-hidden="true">'
        '<svg class="gb-market-wall" viewBox="0 0 1440 900" preserveAspectRatio="xMidYMid slice" focusable="false">'
        '<defs><clipPath id="gb-wall-clip"><rect x="19" y="34" width="728" height="295" rx="3"/></clipPath><pattern id="gb-wall-grid" width="36" height="24" patternUnits="userSpaceOnUse">'
        '<path d="M36 0H0V24" fill="none" stroke="#5689a3" stroke-opacity=".20"/></pattern>'
        '<radialGradient id="gb-wall-ping"><stop stop-color="#6bcfff" stop-opacity=".8"/>'
        '<stop offset="1" stop-color="#6bcfff" stop-opacity="0"/></radialGradient>'
        '<radialGradient id="gb-wall-sky" cx="66%" cy="39%" r="74%"><stop stop-color="#103554" stop-opacity=".8"/>'
        '<stop offset="1" stop-color="#03080e" stop-opacity=".7"/></radialGradient></defs>'
        '<rect width="1440" height="900" fill="url(#gb-wall-sky)"/>'
        + _panel(1,654,-3,.84,6,"MARKET STRUCTURE",10)
        + _panel(2,-116,227,.79,-15,"ORDER FLOW",22)
        + _panel(3,737,606,.74,8,"PARTICIPATION",14)
        + _panel(4,323,226,1.13,-5,"QUANT RESEARCH",0)
        + '</svg></div>'
    )
