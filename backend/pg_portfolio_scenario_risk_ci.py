"""Real disposable PG owner pinned synchronized portfolio branch acceptance."""
from datetime import date,timedelta
from decimal import Decimal as D
from starlette.testclient import TestClient
from pg_identity import PgIdentity
from desk_identity_api import create_app
from gb_backend.database import pg_market as market
from gb_backend.ai.research_evidence import canonical
import uuid

def seed_risk_history(pools):
    start=date(2024,6,1)
    records=[]
    for symbol,isin,sign in (("PFRISKA","INEPRA010011",1),("PFRISKB","INEPRB010011",-1)):
        ins=market.instrument(isin,symbol);p=D(100)
        days=[]
        for i,r in enumerate([0,*([1,-2,3,-1]*5)]):
            p*=1+D(sign*r)/100;day=(start+timedelta(days=i)).isoformat()
            value=p.quantize(D(".00000001"))
            days.append(market.daily_observation(ins,day,value,value,value,value,50,day+"T18:00:00+05:30",value,0,0,"auto_adjust_false",None))
        records.append((ins,days))
    plan=dict(version=1,kind="daily",instruments=[x[0] for x in records],start=start.isoformat(),
              end=(start+timedelta(days=20)).isoformat(),observations=[r for _,rows in records for r in rows])
    assert market.apply_plan(pools["ingest"],plan,market.report(plan)["sha256"])["state"]=="imported"

def save_risk_sources(client):
    refs=[]
    for symbol in ("PFRISKA","PFRISKB"):
        select=dict(exchange="NSE",symbol=symbol,timeframe="daily",window=20)
        report=client.post("/api/workspace/research",json=select)
        assert report.status_code==200,report.text
        saved=client.post("/api/workspace/research/save",json=dict(selection=select,evidence_sha256=report.json()["evidence_sha256"]))
        assert saved.status_code==200,saved.text
        saved=saved.json()
        refs.append(dict(report_id=saved["report_id"],report_sha256=saved["evidence_sha256"],exchange="NSE",symbol=symbol))
    return refs

def exercise_portfolio_scenario_risk(pools):
    seed_risk_history(pools)
    auth=PgIdentity(pools["identity"],pools["workspace"],market_reader=pools["reader"])
    origin="https://desk.example";endpoint="/api/workspace/labs/scenario/board";pw="ci-fixture-password-123"
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as c:
        assert c.post("/api/auth/login",json=dict(username="owner",password=pw)).status_code==200
        refs=save_risk_sources(c)
        members=[dict(exchange="NSE",symbol=x["symbol"],weight="1") for x in refs]
        scope=dict(start="2024-06-01",end="2024-06-21",reports=refs,correlation_stress_pct=100)
        inputs=dict(member_weights={"NSE:PFRISKA":75,"NSE:PFRISKB":25},member_shocks={"NSE:PFRISKA":-10,"NSE:PFRISKB":10},risk_scope=scope,rebalance_cost_bps=20)
        branch=dict(name="Exact portfolio risk",assumptions=dict(spot_shift_pct=0,iv_shift_pp=0,elapsed_days=0,rate_shift_pp=0,cost=0,portfolio_inputs=inputs),shocks={})
        body=dict(kind="portfolio",members=members,draft=None,branches=[branch])
        response=c.post(endpoint,json=body);assert response.status_code==200,response.text
        result=response.json();r=result["branches"][0]["result"]
        risk=r["portfolio_risk"];assert risk["state"]=="observed_common_intervals",risk
        assert risk["common_intervals"]>=10 and D(r["rebalance_evidence"]["one_way_turnover_pct"])==25
        assert r["after_return_pct"]==-5.05 and D(risk["stressed_target_interval_std_pct"])>D(risk["target_interval_std_pct"])
        assert risk["evidence_sha256"]==canonical({k:v for k,v in risk.items() if k!="evidence_sha256"})[1]
        assert c.post(endpoint,json=body).json()==result
        project,lab,panel=[str(uuid.uuid4()) for _ in range(3)]
        layout=dict(active=lab,labs=[dict(id=lab,name="Risk Lab",kind="portfolio",members=members,strategy=None,
            panels=[dict(id=panel,tool="scenario",wide=False,note="",branches=[branch])])])
        save=dict(project_id=project,name="Pinned portfolio risk fixture",revision=0,layout=layout)
        resp=c.post("/api/workspace/labs/projects/save",json=save);assert resp.status_code==200,resp.text
        read=c.post("/api/workspace/labs/projects/read",json=dict(project_id=project))
        assert read.status_code==200,read.text
        persisted=read.json()["layout"]["labs"][0]["panels"][0]["branches"]
        assert c.post(endpoint,json=dict(body,branches=persisted)).json()==result
        c.post("/api/auth/logout",json={})
        assert c.post("/api/auth/login",json=dict(username="alice",password=pw)).status_code==200
        assert c.post(endpoint,json=body).status_code==404
        foreign=dict(save,project_id=str(uuid.uuid4()),name="Foreign risk fixture")
        assert c.post("/api/workspace/labs/projects/save",json=foreign).status_code==404
    print("PINNED PORTFOLIO SCENARIO RISK PASS: exact owner synchronized covariance, stress/turnover, saved project reopen and foreign pin rejection",flush=True)
