"""Private research artifacts, sourced exclusively from authorized saved reports."""
import csv
import io
import json
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo
from decimal import Decimal, localcontext
from .lab_layout import ident, label, selection, member
from .lab_analytics import number, scenario_compare
from .research_evidence import canonical
from .instrument_research import summarize


def report_ids(ids):
    if not isinstance(ids,list) or len(ids)>8:raise ValueError('invalid report references')
    result=[ident(i) for i in ids]
    if len(set(result))!=len(result):raise ValueError('duplicate report reference')
    return result


def notebook_citations(value):
    """Only typed bounded identifiers, immutable content hashes and dates."""
    if not isinstance(value,list) or len(value)>8:raise ValueError('citation limit')
    schemas={
        'strategy_revision':{'strategy_id','snapshot_hash'},
        'backtest_run':{'run_id','strategy_id','snapshot_hash','created_at'},
        'scan_definition':{'scan_id','digest','created_at'},
        'scan_match':{'report_id','instrument_id','evidence_sha256','row_sha256','created_at'},
        'chart_drawing_revision':{'instrument_id','revision','evidence_sha256','created_at'},
        'research_snapshot':{'report_id','evidence_sha256','created_at'},
        'research_range':{'report_id','evidence_sha256','created_at','first','last'},
    }
    out=[];seen=set()
    for item in value:
        if not isinstance(item,dict) or not isinstance(item.get('kind'),str) or item['kind'] not in schemas or set(item)!=(schemas[item['kind']]|{'kind'}):
            raise ValueError('invalid citation type or fields')
        for k,v in item.items():
            if k.endswith('_id'):ident(v)
            elif k in ('digest','evidence_sha256','snapshot_hash','row_sha256') and (not isinstance(v,str) or not re.fullmatch('[a-f0-9]{64}',v)):
                raise ValueError('invalid citation hash')
            elif k=='revision' and (type(v) is not int or not 0<v<2**53):raise ValueError('invalid chart revision')
            elif k=='created_at':
                if not isinstance(v,str) or len(v)>64:raise ValueError('invalid citation timestamp')
                try:stamp=datetime.fromisoformat(v.replace('Z','+00:00'))
                except ValueError:raise ValueError('invalid citation timestamp') from None
                if stamp.utcoffset() is None:raise ValueError('citation timestamp requires timezone')
        if item['kind']=='research_range':
            try:a,b=date.fromisoformat(item['first']),date.fromisoformat(item['last'])
            except (TypeError,ValueError):raise ValueError('invalid citation range') from None
            if a.isoformat()!=item['first'] or b.isoformat()!=item['last'] or a>b:raise ValueError('invalid citation range')
        raw=canonical(item)[0]
        if raw in seen:raise ValueError('duplicate citation')
        seen.add(raw);out.append(dict(item))
    return out


def retained_scan_matches(receipt):
    """Exact selected match rows from immutable owner receipts, never a new scan."""
    from .scan_result_snapshot import mapping
    rows=receipt.get('report',{}).get('bars')
    if not isinstance(rows,list) or not all(isinstance(r,dict) for r in rows):
        raise ValueError('invalid retained scan rows')
    members=[dict(exchange=r.get('exchange'),symbol=r.get('symbol')) for r in rows]
    verified=mapping(receipt,members)
    out=[]
    for row in verified['rows']:
        if row['state']!='match':continue
        ref=dict(kind='scan_match',report_id=verified['report_id'],
                 instrument_id=row['instrument_id'],evidence_sha256=verified['evidence_sha256'],
                 row_sha256=canonical(row)[1],created_at=receipt['created_at'])
        notebook_citations([ref])
        out.append(dict(ref=ref,row=row,scan_page_sha256=verified['scan_page_sha256']))
    return out


def notebook(value):
    if not isinstance(value,dict) or set(value)-{'blocks','citations'}!={'title','tags','hypothesis','decision','tasks','reports'}:
        raise ValueError('invalid notebook')
    def text(v,n):
        if not isinstance(v,str) or len(v)>n:raise ValueError('invalid notebook text')
        return v
    tags=value['tags'];tasks=value['tasks']
    if not isinstance(tags,list) or len(tags)>8 or not isinstance(tasks,list) or len(tasks)>10:
        raise ValueError('notebook limits')
    tags=[label(t,32) for t in tags]
    if len({t.casefold() for t in tags})!=len(tags):raise ValueError('duplicate tags')
    for task in tasks:
        if not isinstance(task,dict) or set(task)!={'text','done'} or type(task['done']) is not bool:raise ValueError('invalid task')
    out=dict(title=text(value['title'],80),tags=tags,hypothesis=text(value['hypothesis'],500),decision=text(value['decision'],500),
                tasks=[dict(text=label(t['text'],120),done=t['done']) for t in tasks],reports=report_ids(value['reports']))
    if 'blocks' in value:
        blocks=value['blocks']
        if not isinstance(blocks,list) or len(blocks)>8:raise ValueError('notebook block limit')
        result=[]
        for block in blocks:
            if not isinstance(block,dict):raise ValueError('invalid notebook block')
            kind=block.get('kind')
            if kind in ('heading','paragraph') and set(block)=={'kind','text'}:
                result.append(dict(kind=kind,text=text(block['text'],120 if kind=='heading' else 500)))
            elif kind=='table' and set(block)=={'kind','rows'}:
                rows=block['rows']
                if not isinstance(rows,list) or not 1<=len(rows)<=8 or any(not isinstance(r,list) for r in rows):
                    raise ValueError('invalid notebook table')
                cols=len(rows[0])
                if not 1<=cols<=4 or any(len(r)!=cols for r in rows):raise ValueError('invalid notebook table width')
                result.append(dict(kind=kind,rows=[[text(cell,80) for cell in row] for row in rows]))
            else:raise ValueError('invalid notebook block')
        out['blocks']=result
    if 'citations' in value:out['citations']=notebook_citations(value['citations'])
    return out


def _daily_receipt(receipt):
    """Verify the immutable report again at the cross-tool import boundary."""
    if not isinstance(receipt,dict):raise ValueError("invalid research receipt")
    try:
        report_id=ident(receipt["report_id"])
        digest=receipt["evidence_sha256"]
        report=receipt["report"]
    except (KeyError,TypeError) as exc:
        raise ValueError("invalid research receipt") from exc
    if not isinstance(digest,str) or not re.fullmatch(r"[a-f0-9]{64}",digest) or not isinstance(report,dict):
        raise ValueError("invalid research receipt")
    raw,actual=canonical(report)
    if actual!=digest:raise ValueError("research receipt digest mismatch")
    report=json.loads(raw)
    if (report.get("timeframe")!="daily" or report.get("live") is not False
            or report.get("execution_eligible") is not False):
        raise ValueError("read-only daily report required")
    try:member(dict(exchange=report["exchange"],symbol=report["symbol"],weight="1"))
    except KeyError as exc:raise ValueError("invalid report instrument") from exc
    bars=report.get("bars")
    if not isinstance(bars,list) or not bars:raise ValueError("daily report observations required")
    metrics=summarize(bars)
    # Cross-tool formulas rely on the actual acquisition stamp and exact
    # reported count. A valid digest alone does not certify these fields.
    # Daily archive identity is an IST date. Capture one clock so an import
    # cannot acquire fabricated future evidence or predate the observation.
    now=datetime.now(ZoneInfo("Asia/Kolkata"))
    for bar in bars:
        stamp=bar.get("fetched_at")
        try:
            acquired=datetime.fromisoformat(stamp.replace("Z","+00:00")) if isinstance(stamp,str) and len(stamp)<=64 else None
        except ValueError as exc:
            raise ValueError("invalid report acquisition timestamp") from exc
        try:
            observed_day=date.fromisoformat(bar["day"])
            if (acquired is None or acquired.utcoffset() is None or acquired>now
                    or observed_day>=now.date() or acquired.astimezone(now.tzinfo).date()<observed_day):
                raise ValueError("invalid report acquisition timestamp")
        except (ValueError,OverflowError) as exc:
            raise ValueError("invalid report acquisition timestamp") from exc
        volume=bar.get("volume")
        if volume is not None:
            if type(volume) not in (str,int) or not re.fullmatch(r"[0-9]{1,19}",str(volume)) or int(volume)>9223372036854775807:
                raise ValueError("invalid report volume")
    if report.get("as_of")!=bars[-1]["day"]:raise ValueError("research receipt observation scope mismatch")
    return report_id,digest,report,metrics


def pinned_results(members,receipts):
    members,_=selection("portfolio",members,None)
    if not isinstance(receipts,list) or len(receipts)>8:raise ValueError("invalid report references")
    allowed={(m["exchange"],m["symbol"]) for m in members};seen=set();ids=set();result=[]
    from .sheet_model_iv import KIND as IV_KIND,pinned_value
    for receipt in receipts:
        if isinstance(receipt,dict) and isinstance(receipt.get("report"),dict) and receipt["report"].get("snapshot_kind")==IV_KIND:
            modeled=pinned_value(receipt)
            if modeled["report_id"] in ids:raise ValueError("duplicate modeled IV pin")
            ids.add(modeled["report_id"]);result.append(modeled);continue
        report_id,digest,r,metrics=_daily_receipt(receipt)
        key=(r["exchange"],r["symbol"])
        if key not in allowed or key in seen or report_id in ids:
            raise ValueError("saved report outside selected daily scope")
        seen.add(key);ids.add(report_id)
        result.append(dict(exchange=key[0],symbol=key[1],bars=r["bars"],metrics=metrics,
                           report_id=report_id,evidence_sha256=digest))
    return result


def dataset(receipt,start,end):
    try:a,b=date.fromisoformat(start),date.fromisoformat(end)
    except (TypeError,ValueError) as exc:raise ValueError("invalid range") from exc
    if a.isoformat()!=start or b.isoformat()!=end or a>b:raise ValueError("invalid range")
    report_id,digest,r,_=_daily_receipt(receipt)
    rows=[x for x in r["bars"] if start<=x["day"]<=end]
    if not 1<=len(rows)<=12:raise ValueError("select one to twelve observed rows")
    cells={};symbol=r["exchange"]+":"+r["symbol"]
    for i,row in enumerate(rows,1):
        cells.update({f"A{i}":symbol,f"B{i}":row["day"],f"C{i}":f"=GB.CLOSEAT(A{i},B{i})",f"D{i}":f"=GB.VOLUMEAT(A{i},B{i})"})
    return dict(cells=cells,rows=rows,report_id=report_id,evidence_sha256=digest,live=False,execution_eligible=False)


def literal_csv(raw):
    from .research_sheet import ROWS,COLS,validate_cells
    if not isinstance(raw,str) or len(raw.encode())>6000:raise ValueError('CSV too large')
    cells={}
    try:
        for i,row in enumerate(csv.reader(io.StringIO(raw,newline=''),strict=True),1):
            if i>ROWS or len(row)>COLS:raise ValueError('CSV exceeds grid')
            for j,v in enumerate(row):
                if v.lstrip().startswith(('=','+','-','@')) and not re.fullmatch(r'[+-]?[0-9]+(?:\.[0-9]+)?',v):
                    raise ValueError('formula-like CSV text is not accepted')
                if v:cells[chr(65+j)+str(i)]=v
    except csv.Error:raise ValueError('invalid CSV') from None
    return validate_cells(cells)


def _scenario_inputs(assumptions):
    """Validate persisted typed model inputs without consulting live data.

    Kind/member/leg binding is checked again by scenario_compare when run.
    Keep each branch JSON bounded; never interpret arbitrary expressions.
    """
    required={'spot_shift_pct','iv_shift_pp','elapsed_days','rate_shift_pp','cost'}
    extras={'equity_inputs','portfolio_inputs','option_overrides'}
    if (not isinstance(assumptions,dict) or not required<=set(assumptions)
            or set(assumptions)-required-extras or len(set(assumptions)&extras)>1):
        raise ValueError('invalid assumptions')
    a=assumptions
    if type(a['elapsed_days']) is not int or not 0<=a['elapsed_days']<=365:
        raise ValueError('invalid elapsed days')
    result=dict(spot_shift_pct=number(a['spot_shift_pct'],-90,200),
                iv_shift_pp=number(a['iv_shift_pp'],-100,100),elapsed_days=a['elapsed_days'],
                rate_shift_pp=number(a['rate_shift_pp'],-20,20),cost=number(a['cost'],0,1e9))
    if 'equity_inputs' in a:
        inputs=a['equity_inputs']
        bounds={'eps':(.000001,10000000),'pe':(.000001,10000000),
                'volume':(0,1000000000000),'earnings_shift_pct':(-90,200),
                'multiple_shift_pct':(-90,200),'volume_shift_pct':(-100,1000)}
        if not isinstance(inputs,dict) or not inputs or set(inputs)-set(bounds):
            raise ValueError('invalid equity inputs')
        result['equity_inputs']={k:number(v,*bounds[k]) for k,v in inputs.items()}
    if 'portfolio_inputs' in a:
        inputs=a['portfolio_inputs']
        if not isinstance(inputs,dict) or not inputs or set(inputs)-{'member_shocks','member_weights','cash_weight_pct','cash_shock_pct','risk_scope','rebalance_cost_bps'}:
            raise ValueError('invalid portfolio inputs')
        typed={}
        for k,v in inputs.items():
            if k in ('member_shocks','member_weights'):
                if (not isinstance(v,dict) or len(v)>8 or any(not isinstance(i,str) or
                        not re.fullmatch(r'(NSE|BSE):[A-Z0-9][A-Z0-9&._-]{0,39}',i) for i in v)):
                    raise ValueError('invalid portfolio input scope')
                limits=(-90,200) if k=='member_shocks' else (0,100)
                typed[k]={i:number(n,*limits) for i,n in v.items()}
            elif k=='risk_scope':
                from .portfolio_scenario_risk import validate_risk_scope
                typed[k]=validate_risk_scope(v)
            elif k=='rebalance_cost_bps':
                typed[k]=number(v,0,1000)
            else:
                typed[k]=number(v,0,100) if k=='cash_weight_pct' else number(v,-100,200)
        result['portfolio_inputs']=typed
    if 'option_overrides' in a:
        overrides=a['option_overrides']
        if not isinstance(overrides,list) or not 1<=len(overrides)<=8:
            raise ValueError('invalid option overrides')
        seen=set();typed=[]
        for row in overrides:
            if (not isinstance(row,dict) or not {'leg'}<set(row) or
                    set(row)-{'leg','strike','quantity','entry'} or type(row['leg']) is not int or
                    not 1<=row['leg']<=8 or row['leg'] in seen):
                raise ValueError('invalid option override')
            item={'leg':row['leg']};seen.add(row['leg'])
            if 'strike' in row:item['strike']=number(row['strike'],.01,10000000)
            if 'entry' in row:item['entry']=number(row['entry'],0,10000000)
            if 'quantity' in row:
                if type(row['quantity']) is not int or not 1<=row['quantity']<=1000000:
                    raise ValueError('invalid unit quantity')
                item['quantity']=row['quantity']
            typed.append(item)
        result['option_overrides']=typed
    return result


def branches(value):
    if not isinstance(value,list) or len(value)>6:raise ValueError('scenario limit')
    out=[];seen=set()
    for row in value:
        if not isinstance(row,dict) or set(row)!={'name','assumptions','shocks'}:raise ValueError('invalid scenario')
        name=label(row['name'],60);a=_scenario_inputs(row['assumptions']);s=row['shocks']
        if name.casefold() in seen:raise ValueError('duplicate scenario')
        seen.add(name.casefold())
        if not isinstance(s,dict) or len(s)>8 or any(not isinstance(k,str) or not re.fullmatch(r'(NSE|BSE):[A-Z0-9][A-Z0-9&._-]{0,39}',k) for k in s):raise ValueError('invalid shock scope')
        if s and set(a)&{'equity_inputs','portfolio_inputs','option_overrides'}:
            raise ValueError('legacy member shocks cannot be combined with typed inputs')
        out.append(dict(name=name,assumptions=a,shocks={k:number(v,-90,200) for k,v in s.items()}))
    return out


def board(kind,members,draft,rows,*,load_receipt=None):
    selected,_=selection(kind,members,None);out=[];risk_bytes=0
    for b in branches(rows):
        a=b['assumptions'];s=b['shocks']
        if not s:
            inputs=a.get("portfolio_inputs",{})
            risk=inputs.get("risk_scope")
            rebalance=inputs.get("rebalance_cost_bps")
            if risk is not None or rebalance is not None:
                if kind!="portfolio" or draft is not None:raise ValueError("portfolio branch inputs require portfolio Lab")
                ordinary={k:v for k,v in inputs.items() if k not in ("risk_scope","rebalance_cost_bps")}
                calculation=dict(a,portfolio_inputs=ordinary)
                r=scenario_compare(kind,selected,draft,calculation)
                from .portfolio_scenario_risk import pinned_portfolio_risk,modeled_turnover
                from .lab_analytics import _scenario_receipt
                r.pop("version",None);r["assumptions"]=a
                if risk is not None:
                    if load_receipt is None:raise ValueError("authorized saved portfolio risk reports required")
                    r["portfolio_risk"]=pinned_portfolio_risk(selected,ordinary,risk,load_receipt)
                    r["correlation_state"]=r["portfolio_risk"]["state"]
                    risk_bytes+=len(canonical(r["portfolio_risk"])[0].encode("utf-8"))
                    if risk_bytes>524288:raise ValueError("portfolio comparison risk evidence exceeds 512 KiB; compare fewer branches or narrower intervals")
                if rebalance is not None:
                    turnover,net=modeled_turnover(selected,ordinary,a["spot_shift_pct"],rebalance)
                    r["rebalance_evidence"]=turnover
                    r["rebalance"]="explicit hypothetical pre-shock rebalance"
                    r["after_return_pct"]=r["delta_return_pct"]=round(float(net),8)
                r=_scenario_receipt(r,None)
            else:r=scenario_compare(kind,selected,draft,a)
        else:
            keys={m['exchange']+':'+m['symbol'] for m in selected}
            if kind=='options' or not selected or set(s)-keys or draft is not None or any(a[k] for k in ('iv_shift_pp','elapsed_days','rate_shift_pp','cost')):
                raise ValueError('member shocks require selected equity context')
            with localcontext() as ctx:
                ctx.prec=40;total=sum(Decimal(m['weight']) for m in selected);parts=[];change=Decimal(0)
                for m in selected:
                    key=m['exchange']+':'+m['symbol'];w=Decimal(m['weight'])/total;shock=Decimal(str(s.get(key,a['spot_shift_pct'])))
                    change+=w*shock;parts.append(dict(instrument=key,weight_pct=format(w*100,'.6f'),shock_pct=str(shock),contribution_pp=format(w*shock,'.6f')))
            r=dict(baseline=selected,before_return_pct=0,after_return_pct=format(change,'.6f'),delta_return_pct=format(change,'.6f'),contributions=parts,method='Fixed initial weights, instantaneous modeled shocks')
        receipt=dict(branch=b,result=r,live=False,execution_eligible=False)
        out.append(dict(receipt,evidence_sha256=canonical(receipt)[1]))
    return dict(branches=out,live=False,execution_eligible=False)
