"""Canonical bounded drawing anchors, independent of chart timeframe or orders."""
import math

DRAWING_ANCHORS={"horizontal":1,"vertical":1,"trendline":2,"range":2,
                 "rectangle":2,"fibonacci":2,"channel":3}


def validate_chart_drawings(version,drawings):
    if type(version) is not int or not 0<=version<2**53-1 or not isinstance(drawings,list) or len(drawings)>32:
        raise ValueError("invalid chart layout")
    for drawing in drawings:
        if not isinstance(drawing,dict) or set(drawing)!={"kind","anchors"} or not isinstance(drawing["kind"],str) or drawing["kind"] not in DRAWING_ANCHORS:
            raise ValueError("invalid drawing")
        kind,anchors=drawing["kind"],drawing["anchors"]
        if not isinstance(anchors,list) or len(anchors)!=DRAWING_ANCHORS[kind]:raise ValueError("invalid anchors")
        for a in anchors:
            if not isinstance(a,dict) or set(a)!={"time_ms","price"}:raise ValueError("invalid anchor")
            if type(a["time_ms"]) is not int or not 946684800000<=a["time_ms"]<=4102444800000:raise ValueError("invalid timestamp")
            p=a["price"]
            if type(p) not in (int,float) or not 0<p<1e12 or not math.isfinite(p):raise ValueError("invalid price")
        if len(anchors)>1:
            a,b=anchors[:2]
            if a['time_ms']==b['time_ms']:raise ValueError('identical drawing timestamps')
            if kind in ('fibonacci','rectangle') and a['price']==b['price']:raise ValueError('zero drawing price range')
            if kind=='channel':
                c=anchors[2];delta=(b['price']-a['price'])/(b['time_ms']-a['time_ms']);offset=c['price']-(a['price']+delta*(c['time_ms']-a['time_ms']))
                if not math.isfinite(offset) or offset==0:raise ValueError('zero or invalid parallel channel width')
    return drawings
