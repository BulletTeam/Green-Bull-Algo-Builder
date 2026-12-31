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

def _book_scope(item, *, rows=True, require_complete=False, dhan=False):
    """Classify normalized metadata without coercing absence or wrong types.

    Kotak's bounded normalized pack has no per-book complete flag. Groww
    pagination and Dhan's observed-book contract explicitly provide it.
    Count/truncated are optional transport metadata, never a repair for
    an incomplete source book.
    """
    if not isinstance(item,dict):return "unavailable"
    if "applicable" in item:
        if type(item["applicable"]) is not bool:return "invalid"
        if item["applicable"] is False:
            return "invalid" if item.get("ok") is True or item.get("state")=="observed" else "not_applicable"
    if dhan:
        if item.get("state")!="observed":return "unavailable"
        if "ok" in item and item["ok"] is not True:return "invalid"
    elif item.get("ok") is not True:return "unavailable"
    partial=False
    if "complete" in item:
        if type(item["complete"]) is not bool:return "invalid"
        partial=item["complete"] is False
    elif require_complete:return "invalid"
    if "truncated" in item:
        if type(item["truncated"]) is not bool:return "invalid"
        partial=partial or item["truncated"] is True
    data=item.get("data")
    if rows:
        if not isinstance(data,list) or len(data)>10000 or any(not isinstance(row,dict) for row in data):
            return "invalid"
        if "count" in item:
            count=item["count"]
            if type(count) is not int or not 0<=count<=10000:return "invalid"
            if count<len(data) or (count!=len(data) and item.get("truncated") is False):
                return "invalid"
            partial=partial or count>len(data)
    elif not isinstance(data,dict) or "count" in item:
        return "invalid"
    return "partial" if partial else "reported"


def reported_amount(item, fields, identity, *, nonnegative=False, require_complete=False, dhan=False):
    """Exact total of complete normalized report rows, not a live valuation."""
    unavailable={"state":"unavailable","value":None,"rows":None}
    scope=_book_scope(item,require_complete=require_complete,dhan=dhan)
    if scope=="not_applicable":return dict(unavailable,state="not_applicable")
    if scope!="reported":
        return dict(unavailable,state="incomplete") if scope in ("partial","invalid") else unavailable
    rows=item["data"]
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
                if (any(not isinstance(k,str) or not 1<=len(k)<=128 or k!=k.strip()
                        or any(ord(ch)<32 for ch in k) for k in key) or key in seen):
                    raise ValueError
                seen.add(key)
                value=Decimal(1)
                for field in fields:value*=amount(row[field])
                total+=value
        except (KeyError,TypeError,ValueError,InvalidOperation):
            return dict(unavailable,state="missing_or_invalid_evidence",rows=len(rows))
        return {"state":"reported","value":format(total,"f"),"rows":len(rows)}


def _provider(report):
    provider=report.get("provider")
    source=report.get("source")
    known={"kotak":"kotak_account_observation","groww":"groww_account_observation",
           "dhan":"dhan_account_observation"}
    if provider is None and source==known["dhan"]:return "dhan"
    if not isinstance(provider,str) or provider not in known:return None
    if "source" in report and source!=known[provider]:return None
    return provider


def portfolio_totals(report):
    if not isinstance(report,dict):report={}
    books=report.get("reports")
    if not isinstance(books,dict):books={}
    provider=_provider(report)
    verified=(report.get("account_independently_verified") is True if provider=="kotak" else
              report.get("account_ucc_matched") is True if provider in ("groww","dhan") else False)
    require_complete=provider in ("groww","dhan")
    dhan=provider=="dhan"
    def coverage(kind,item):
        scope=_book_scope(item,rows=kind not in ("limits","margin"),
                          require_complete=require_complete,dhan=dhan)
        return scope if scope in ("not_applicable","reported","partial") else "unavailable"
    result={"source":"broker_report_rows","live":False,"account_total_pnl":None,
            "execution_eligible":False,"account_identity_verified":verified,
            "coverage":{k:coverage(k,v) for k,v in books.items()} if provider else {}}
    def total(name,kind,fields,identity,*,nonnegative=False):
        tally=reported_amount(books.get(kind),fields,identity,nonnegative=nonnegative,
                              require_complete=require_complete,dhan=dhan)
        result[name]=tally
        # A complete envelope is not enough if its required row evidence
        # is malformed. Keep displayed proof coverage consistent with it.
        if tally["state"]=="missing_or_invalid_evidence" and result["coverage"].get(kind)=="reported":
            result["coverage"][kind]="unavailable"
    if provider=="groww" and verified:
        total("holding_cost","holdings",("quantity","average_price"),("isin",),nonnegative=True)
        for segment in ("cash","fno"):
            total("realised_"+segment,"positions_"+segment,("realised_pnl",),("exchange","symbol","product"))
    elif provider=="dhan" and verified:
        total("holding_cost","holdings",("quantity","average_price"),("isin","exchange","security_id"),nonnegative=True)
    elif provider=="kotak":
        total("holding_market_value","holdings",("market_value",),("segment","symbol"),nonnegative=True)
    return result


def esc(value):
    return escape(str(value),quote=True)

def render(report):
    if not isinstance(report,dict) or _provider(report)!="kotak" or report.get("live_orders_enabled") is not False:
        raise ValueError("Invalid read-only report")
    totals=portfolio_totals(report)
    books=report.get("reports") if isinstance(report.get("reports"),dict) else {}
    complete=report.get("complete") is True and all(totals["coverage"].get(k)=="reported"
                                                   for k in ("holdings","limits","positions","orders","trades"))
    proof=("Account identity independently verified at broker session; not complete reconciliation."
           if totals["account_identity_verified"] else "Account identity not independently verified.")
    parts=['<!doctype html><html lang="en"><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width, initial-scale=1">',
           '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">',
           '<title>Green Bull | Kotak portfolio snapshot</title>',
           '<style>body{font:16px system-ui,sans-serif;background:#0c1911;color:#e5f4e8;margin:0;padding:18px}main{max-width:1000px;margin:auto}section{border:1px solid #405949;border-radius:12px;padding:14px;margin:16px 0}h1,h2{margin:8px 0}p{line-height:1.5}.scroll{overflow:auto}table{border-collapse:collapse;width:100%}td,th{text-align:left;padding:10px;border-bottom:1px solid #405949;white-space:nowrap}th{color:#9bc9a7}.warn{color:#ffd17d}</style>',
           '<main><h1>Green Bull · Kotak Neo</h1><p>Private read-only portfolio snapshot · No live orders</p>',
           '<p>Fetched at '+esc(report.get("observed_at","Unavailable"))+' (UTC). Not a live feed or atomic broker snapshot. '+proof+'</p>',
           '<p class="warn">'+("All five reports received." if complete else "Partial fetch — unavailable reports are not empty books.")+'</p>']
    for kind in ("holdings","limits","positions","orders","trades"):
        parts.append("<section><h2>"+esc(kind.title())+"</h2>")
        item=books.get(kind)
        if not isinstance(item,dict) or item.get("ok") is not True:
            parts.append('<p class="warn">Unavailable'+(" · "+esc(item.get("error","unknown")) if isinstance(item,dict) else " · not requested")+"</p></section>")
            continue
        scope=_book_scope(item,rows=kind!="limits")
        rows=item.get("data")
        if (kind=="limits" and not isinstance(rows,dict) or kind!="limits" and
                (not isinstance(rows,list) or len(rows)>10000 or any(not isinstance(row,dict) for row in rows))):
            parts.append('<p class="warn">Unavailable: invalid report evidence.</p></section>')
            continue
        if scope!="reported" or totals["coverage"].get(kind)!="reported":
            parts.append('<p class="warn">Partial or unqualified book; only returned data is shown.</p>')
        if kind=="limits":
            for key in LIMIT_FIELDS:
                parts.append("<p>"+esc(key)+": "+("₹"+esc(rows[key]) if key in rows else "Unavailable")+"</p>")
        elif not rows:
            parts.append("<p>No records returned.</p>" if scope=="reported" else
                         "<p>Empty display is not evidence of an empty book.</p>")
        else:
            if kind=="holdings":
                total=totals["holding_market_value"]
                label="₹"+esc(total["value"]) if total["value"] is not None else "Unavailable"
                parts.append("<p>Holdings returned: "+str(len(rows))+" · Reported market value sum: "+label+"</p>")
            cols=COLUMNS[kind]
            parts.append('<div class="scroll"><table><thead><tr>'+''.join("<th>"+esc(k.replace("_"," ").title())+"</th>" for k in cols)+"</tr></thead><tbody>")
            for row in rows:
                parts.append("<tr>"+''.join("<td>"+esc(row.get(k,"Unavailable"))+"</td>" for k in cols)+"</tr>")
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
