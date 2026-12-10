"""Private, standalone offline HTML rendering of normalized Kotak reports."""
from decimal import Decimal, InvalidOperation, localcontext
from html import escape
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
COLUMNS = {
    "holdings": ("symbol","segment","quantity","average_price","market_value"),
    "positions": ("symbol","segment","product","quantity"),
    "orders": ("order_id","symbol","quantity","status"),
    "trades": ("order_id","symbol","quantity","filled_quantity"),
}
LIMIT_FIELDS=("Net","MarginUsed","CollateralValue")

def reported_amount(item, fields, identity, *, nonnegative=False):
    """Exact total of complete normalized report rows, not a live valuation."""
    unavailable={"state":"unavailable","value":None,"rows":None}
    if not isinstance(item,dict):return unavailable
    if item.get("applicable") is False:return dict(unavailable,state="not_applicable")
    if item.get("ok") is not True:return unavailable
    rows=item.get("data")
    if (not isinstance(rows,list) or len(rows)>10000 or item.get("complete") is False
            or item.get("truncated") is True or item.get("count",len(rows))!=len(rows)):
        return dict(unavailable,state="incomplete")
    def amount(v):
        if type(v) not in (str,int) or len(str(v))>48:raise ValueError
        n=Decimal(v)
        if (not n.is_finite() or abs(n)>Decimal("1e15") or
                not -18<=n.as_tuple().exponent<=18 or (nonnegative and n<0)):
            raise ValueError
        return n
    seen=set()
    with localcontext() as ctx:
        ctx.prec=80
        total=Decimal(0)
        try:
            for row in rows:
                key=tuple(row[k] for k in identity)
                if any(not isinstance(k,str) or not k for k in key) or key in seen:raise ValueError
                seen.add(key)
                value=Decimal(1)
                for field in fields:value*=amount(row[field])
                total+=value
        except (KeyError,TypeError,ValueError,InvalidOperation):
            return dict(unavailable,state="missing_or_invalid_evidence",rows=len(rows))
        return {"state":"reported","value":format(total,"f"),"rows":len(rows)}


def portfolio_totals(report):
    books=report.get("reports",{})
    result={"source":"broker_report_rows","live":False,"account_total_pnl":None,
            "execution_eligible":False,"account_identity_verified":report.get("account_ucc_matched") is True or report.get("account_independently_verified") is True,
            "coverage":{k:("not_applicable" if isinstance(v,dict) and v.get("applicable") is False else
                "unavailable" if not isinstance(v,dict) or v.get("ok") is not True else
                "partial" if v.get("complete") is False or v.get("truncated") is True else "reported") for k,v in books.items()}}
    if report.get("provider")=="groww" and report.get("account_ucc_matched") is True:
        result["holding_cost"]=reported_amount(books.get("holdings"),("quantity","average_price"),("isin",),nonnegative=True)
        for segment in ("cash","fno"):
            result["realised_"+segment]=reported_amount(books.get("positions_"+segment),
                ("realised_pnl",),("exchange","symbol","product"))
    elif (report.get("provider")=="dhan" or report.get("source")=="dhan_account_observation") and report.get("account_ucc_matched") is True:
        item=books.get("holdings",{})
        normalized=dict(item,ok=item.get("state")=="observed" and item.get("complete") is True)
        result["holding_cost"]=reported_amount(normalized,("quantity","average_price"),("isin","exchange","security_id"),nonnegative=True)
        result["coverage"]={k:("reported" if isinstance(v,dict) and v.get("state")=="observed" and v.get("complete") is True else "partial" if isinstance(v,dict) and v.get("state")=="observed" else "unavailable") for k,v in books.items()}
    elif report.get("provider")=="kotak":
        result["holding_market_value"]=reported_amount(books.get("holdings"),("market_value",),
            ("segment","symbol"),nonnegative=True)
    return result


def esc(value):
    return escape(str(value),quote=True)

def render(report):
    if report.get("provider")!="kotak" or report.get("live_orders_enabled") is not False:
        raise ValueError("Invalid read-only report")
    parts=['<!doctype html><html lang="en"><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width, initial-scale=1">',
           '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">',
           '<title>Green Bull | Kotak portfolio snapshot</title>',
           '<style>body{font:16px system-ui,sans-serif;background:#0c1911;color:#e5f4e8;margin:0;padding:18px}main{max-width:1000px;margin:auto}section{border:1px solid #405949;border-radius:12px;padding:14px;margin:16px 0}h1,h2{margin:8px 0}p{line-height:1.5}.scroll{overflow:auto}table{border-collapse:collapse;width:100%}td,th{text-align:left;padding:10px;border-bottom:1px solid #405949;white-space:nowrap}th{color:#9bc9a7}.warn{color:#ffd17d}</style>',
           '<main><h1>Green Bull · Kotak Neo</h1><p>Private read-only portfolio snapshot · No live orders</p>',
           '<p>Fetched at '+esc(report["observed_at"])+' (UTC). Not a live feed or atomic broker snapshot. Account identity not independently verified.</p>',
           '<p class="warn">'+("All five reports received." if report["complete"] else "Partial fetch — unavailable reports are not empty books.")+'</p>']
    for kind in ("holdings","limits","positions","orders","trades"):
        parts.append("<section><h2>"+esc(kind.title())+"</h2>")
        item=report["reports"].get(kind)
        if not item or not item.get("ok"):
            parts.append('<p class="warn">Unavailable'+(" · "+esc(item.get("error","unknown")) if item else " · not requested")+"</p></section>")
            continue
        rows=item["data"]
        if kind=="limits":
            for key in LIMIT_FIELDS:
                parts.append("<p>"+esc(key)+": "+("₹"+esc(rows[key]) if key in rows else "Unavailable")+"</p>")
        elif not rows:
            parts.append("<p>No records returned.</p>")
        else:
            if kind=="holdings":
                total=portfolio_totals(report)["holding_market_value"]
                label="₹"+esc(total["value"]) if total["value"] is not None else "Unavailable"
                parts.append("<p>Holdings returned: "+str(len(rows))+" · Reported market value sum: "+label+"</p>")
            cols=COLUMNS[kind]
            parts.append('<div class="scroll"><table><thead><tr>'+''.join("<th>"+esc(k.replace("_"," ").title())+"</th>" for k in cols)+"</tr></thead><tbody>")
            for row in rows:
                parts.append("<tr>"+''.join("<td>"+esc(row[k])+"</td>" for k in cols)+"</tr>")
            parts.append("</tbody></table></div>")
        parts.append("</section>")
    parts.append("</main></html>")
    return "".join(parts)

def save(report,destination):
    import stat
    path=Path(destination).expanduser().absolute()
    parent=path.parent
    st=parent.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:
        raise PermissionError("Report directory must be private (0700)")
    parent=parent.resolve()
    if parent==ROOT or ROOT in parent.parents or path.suffix.lower()!=".html":
        raise ValueError("Report must be an HTML file outside the repository")
    payload=render(report).encode("utf-8")
    path=parent/path.name
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    try:
        with os.fdopen(fd,"wb") as out:
            out.write(payload);out.flush();os.fsync(out.fileno())
    except BaseException:
        path.unlink(missing_ok=True)
        raise
