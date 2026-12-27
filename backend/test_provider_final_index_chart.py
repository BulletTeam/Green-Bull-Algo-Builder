"""Offline evidence for the read-only provider-final Chart Terminal."""
import contextlib
import datetime as dt
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace
from unittest import TestCase, main, skipUnless
from unittest.mock import Mock, patch

from starlette.testclient import TestClient

from desk_auth import Denied
from desk_identity_api import COOKIE, create_app
from gb_backend.database import pg_index_minutes as market
from gb_backend.database.pg_market import MarketMixin
from gb_backend.database.reference_plans import session_row

DAY = dt.date(2026,12,14)
NOW = dt.datetime.combine(DAY,dt.time(9,18,10),market.IST)
DOC = "https://nsearchives.nseindia.com/content/circulars/CMTR71769.pdf"
ROUTE = "/api/workspace/charts/index-provider-minutes"


def reviewed(status="open", *, review=True):
    day=DAY.isoformat()
    row=session_row("NSE_EQ",day,status,DOC,[("09:15","15:30",DOC)] if status=="open" else [])
    if review:
        row["source_review"]=dict(fetched_at="2025-12-01T12:00:00+00:00",
                                  valid_from="2026-01-01",valid_through="2026-12-31")
    return {("NSE_EQ",day):row}


def candle(minute, *, day=DAY, revision_ties=1):
    start=dt.datetime.combine(day,dt.time(9,minute),market.IST).astimezone(dt.timezone.utc)
    return dict(minute_start=start,open=100,high=102,low=99,close=101,volume=12,revision_ties=revision_ties)


class Pool:
    service="reader"

    def __init__(self, rows=(), available=True):
        self.settings=[]
        self.calls=[]
        self.conn=self
        self.rows=rows
        self.available=available

    @contextlib.contextmanager
    def transaction(self):
        yield self

    def exec_driver_sql(self,sql):
        self.settings.append(sql)

    def execute(self,sql,params=None):
        self.calls.append((str(sql),params))
        if params is None:
            return SimpleNamespace(one=lambda:(self.available,)*3)
        return SimpleNamespace(mappings=lambda:SimpleNamespace(all=lambda:self.rows))


class ProviderIndexTests(TestCase):
    def test_exact_nifty_and_banknifty_provider_final_snapshot(self):
        for code,key in (("BN","NSE_INDEX|Nifty Bank"),("N50","NSE_INDEX|Nifty 50")):
            with self.subTest(code=code), patch("gb_backend.database.market_inspector.calendar_rows",
                                               return_value=reviewed()):
                pool=Pool([candle(x) for x in (15,16,17)])
                result=market.provider_final_index_minutes(pool,code,now=NOW)
            self.assertEqual(result["symbol"],code)
            self.assertEqual(result["trade_day"],DAY.isoformat())
            self.assertEqual(result["state"],"stored_closed_minutes")
            self.assertFalse(result["live"])
            self.assertFalse(result["execution_eligible"])
            self.assertEqual(result["closed_minutes_expected"],3)
            self.assertEqual(len(result["chart_minutes"]),3)
            first=result["chart_minutes"][0]
            self.assertEqual(first["start_ms"],int(candle(15)["minute_start"].timestamp()*1000))
            self.assertEqual(first["calendar_digest"],reviewed()[("NSE_EQ",DAY.isoformat())]["evidence_digest"])
            self.assertEqual(pool.calls[-1][1],dict(day=DAY,key=key,asof=NOW))
            self.assertIn("REPEATABLE READ, READ ONLY",pool.settings[0])
            sql=pool.calls[-1][0]
            for condition in ("m.segment='NSE_EQ'", "t.kind='index'", "m.provider='upstox'",
                              "o.finality='provider_final'", "o.observed_at<=:asof", "interval '65 seconds'"):
                self.assertIn(condition,sql)
            self.assertNotIn("index_minute_bars",sql)

    def test_absent_schema_unreviewed_stale_closed_and_unstarted_sessions_are_explicit(self):
        cases=[
            (False,reviewed(),NOW,"storage_unavailable"),
            (True,{},NOW,"calendar_unreviewed"),
            (True,reviewed(review=False),NOW,"calendar_stale"),
            (True,reviewed("closed"),NOW,"session_closed"),
            (True,reviewed(),dt.datetime.combine(DAY,dt.time(9,16,4),market.IST),"waiting_for_first_close"),
        ]
        for ready,calendar,stamp,state in cases:
            with self.subTest(state=state),patch("gb_backend.database.market_inspector.calendar_rows",return_value=calendar):
                pool=Pool(available=ready)
                result=market.provider_final_index_minutes(pool,"BN",now=stamp)
                self.assertEqual(result["state"],state)
                self.assertEqual(result["chart_minutes"],[])
                self.assertEqual(len(pool.calls),1)

    def test_stale_gaps_and_bad_rows_never_become_live_or_complete(self):
        cases=[
            ([],"provider_minutes_unavailable",0),
            ([candle(15)],"stored_behind_expected",1),
            ([candle(15),candle(17)],"stored_with_gaps",2),
            ([candle(18)],"invalid_provider_evidence",0),
            ([candle(15,day=DAY-dt.timedelta(days=1))],"invalid_provider_evidence",0),
            ([candle(15,revision_ties=2)],"invalid_provider_evidence",0),
        ]
        for rows,state,count in cases:
            with self.subTest(state=state),patch("gb_backend.database.market_inspector.calendar_rows",return_value=reviewed()):
                result=market.provider_final_index_minutes(Pool(rows),"BN",now=NOW)
                self.assertEqual(result["state"],state)
                self.assertEqual(len(result["chart_minutes"]),count)
                self.assertFalse(result["live"])
                self.assertFalse(result["execution_eligible"])

    def test_wrong_symbol_and_unsafe_pool_rejected_before_sql(self):
        for symbol in ("FIN","NIFTY","NSE_INDEX|Nifty Bank",["BN"]):
            with self.subTest(symbol=symbol),self.assertRaises(ValueError):
                market.provider_final_index_minutes(Pool(),symbol,now=NOW)
        pool=Pool()
        pool.service="ingest"
        with self.assertRaises(Denied):
            market.provider_final_index_minutes(pool,"BN",now=NOW)
        self.assertEqual(pool.calls,[])

    def test_signed_route_rechecks_principal_and_rejects_extra_fields(self):
        origin="https://desk.example.test"
        host=SimpleNamespace(identity=Pool(),market_reader=Pool(),principal=Mock(return_value={"uid":"owner"}))
        def adapter(token,body):
            if token!="signed":
                raise Denied("authentication_required")
            return MarketMixin.workspace_index_provider_minutes(host,token,body)
        auth=SimpleNamespace(workspace_index_provider_minutes=adapter)
        for name in ("notes","add_note","delete_note","deactivate","admin_users","reactivate","imports",
                     "import_snapshot","holdings"):
            setattr(auth,name,Mock())
        with (patch.object(market,"provider_final_index_minutes",return_value={"symbol":"BN"}) as read,
              TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as client):
            self.assertEqual(client.post(ROUTE,json={"symbol":"BN"}).status_code,401)
            read.assert_not_called()
            client.cookies.set(COOKIE,"signed")
            self.assertEqual(client.post(ROUTE,json={"symbol":"BN","source_key":"arbitrary"}).status_code,400)
            read.assert_not_called()
            got=client.post(ROUTE,json={"symbol":"BN"})
            self.assertEqual(got.status_code,200)
            self.assertEqual(got.json(),{"symbol":"BN"})
            read.assert_called_once_with(host.market_reader,"BN")
            self.assertEqual(host.principal.call_count,2)
        host.principal.side_effect=[{"uid":"owner"},{"uid":"new-owner"}]
        with patch.object(market,"provider_final_index_minutes",return_value={"symbol":"BN"}),self.assertRaises(Denied):
            adapter("signed",{"symbol":"BN"})

    @skipUnless(shutil.which("node"),"JavaScript execution is required")
    def test_quant_chart_keeps_archive_fallback_and_fences_stale_responses(self):
        src=(Path(__file__).parent/"gb_backend/web/desk/quant_lab_shell.py").read_text()
        js=src[src.index("async function openQuantProviderIndexChart("):src.index("function openQuantAnalysis(")]
        script=r"""
const vm=require('node:vm'),assert=require('node:assert/strict');
const archive=[],rendered=[],pending=[],elements={'#quantChartPlot':{children:[],append(...a){this.children.push(...a)}},'#quantChartStatus':{}};
const context={quantChartRequest:0,gbQuantPage:'stock',quantSelectedInstrument:{exchange:'INDEX',symbol:'BN'},
  quantInstrumentReport:null,quantInstrumentChart:null,$:id=>elements[id],h:(tag,attrs,text)=>({tag,attrs,text}),
  showQuantPage(page){context.gbQuantPage=page},
  clearQuantChart(){context.quantChartRequest++;elements['#quantChartPlot'].children=[];},
  openQuantAnalysis(...args){archive.push(args)},quantSession:{request(path,body){return new Promise(resolve=>pending.push({path,body,resolve}));}},
  DESK_CHART_TIMEFRAMES:[60,180,300,900,1800,3600],
  DeskCandleChart:class {constructor(host,options){assert.equal(options.displayStyles,true);assert.equal(options.liveRunTimeframes,undefined);this.toolbar={append(){}};}
    enableMinuteTimeframes(tf){this.displayInterval=tf;}
    update(r){rendered.push(r);this.masterMinutes=r.chart.closed;this.bars=r.chart.closed;}
    updateStored(r){rendered.push(r);this.bars=r.chart_periods;}}};
vm.createContext(context);
vm.runInContext(process.argv[1],context);
const first=Date.parse('2026-12-14T09:15:00+05:30');
const bar=(start=first)=>({start_ms:start,calendar_known:true,calendar_digest:'a'.repeat(64),
 session_start_ms:first,session_end_ms:first+375*60000,open:'10',high:'11',low:'9',close:'10',volume:null});
function receipt(symbol,extras={}){return {symbol,exchange:'INDEX',source:'stored_upstox_provider_final',state:'stored_closed_minutes',
  chart_minutes:[bar()],closed_minutes_expected:1,latest_ist:'2026-12-14T09:15:00+05:30',
  trade_day:'2026-12-14',live:false,execution_eligible:false,...extras};}
(async()=>{
 const bn=context.openQuantChart();
 assert.equal(pending[0].path,'/api/workspace/charts/index-provider-minutes');
 assert.equal(pending[0].body.symbol,'BN');
 elements['#quantChartPlot'].children[1].attrs.on.click();
 assert.equal(archive[0][1],'daily');
 context.quantSelectedInstrument={exchange:'INDEX',symbol:'N50'};
 const n50=context.openQuantChart();
 pending[0].resolve(receipt('BN'));
 await bn;
 assert.equal(rendered.length,0);
 pending[1].resolve(receipt('N50'));
 await n50;
 assert.equal(rendered[0].instrument[1],'N50');
 assert.equal(rendered[0].chart.current,null);
 assert.match(elements['#quantChartStatus'].textContent,/Not live/);
 const missing=context.openQuantChart();
 pending[2].resolve(receipt('N50',{state:'provider_minutes_unavailable',chart_minutes:[]}));
 await missing;
 assert.match(elements['#quantChartStatus'].textContent,/No verified Upstox minutes/);
 assert.equal(rendered.length,1);
 elements['#quantChartPlot'].children[1].attrs.on.click();
 assert.equal(archive[1][0].symbol,'N50');
 const archiveReceipt=(symbol)=>({exchange:'INDEX',symbol,instrument_key:symbol,source:'legacy_gb_spot',
   timeframe:'daily',window:120,chart_periods:[],period_quality:{current_period_excluded:true},
   status:'no_proven_period',live:false,execution_eligible:false,provider_verified:false,
   calendar_scope:'regular_reviewed_sessions_only',evidence_sha256:'b'.repeat(64)});
 const daily=elements['#quantChartPlot'].children[0].attrs.on.click();
 assert.equal(pending[3].path,'/api/workspace/research');assert.equal(pending[3].body.symbol,'N50');
 pending[3].resolve(archiveReceipt('N50'));await daily;
 assert.match(elements['#quantChartStatus'].textContent,/No verified completed daily archive/);
 const minute=elements['#quantChartPlot'].children[0].attrs.on.click();
 assert.equal(pending[4].path,'/api/workspace/charts/index-provider-minutes');
 pending[4].resolve(receipt('N50',{state:'provider_minutes_unavailable',chart_minutes:[]}));await minute;
 context.quantSelectedInstrument={exchange:'INDEX',symbol:'SEN'};
 const sen=context.openQuantChart();
 assert.equal(pending[5].path,'/api/workspace/research');assert.equal(pending[5].body.symbol,'SEN');
 pending[5].resolve(archiveReceipt('SEN'));await sen;
 assert.equal(pending.length,6);
 context.quantSelectedInstrument={exchange:'INDEX',symbol:'BN'};
 for(const invalid of [
  {closed_minutes_expected:2}, // contradictory complete claim
  {state:'stored_with_gaps'},  // gap claim with count equality
  {latest_ist:'2026-12-14T09:16:00+05:30'},
  {trade_day:'2026-12-15'},
  {chart_minutes:[bar(first+86400000)]},
  {chart_minutes:[{...bar(),calendar_known:false}]},
  {chart_minutes:[{...bar(),calendar_digest:'invalid'}]},
  {chart_minutes:[{...bar(),session_end_ms:first}]},
  {chart_minutes:[{...bar(),start_ms:first+1}]},
 ]){
  const count=rendered.length,req=context.openQuantChart();
  pending.at(-1).resolve(receipt('BN',invalid));await req;
  assert.equal(rendered.length,count,'bad coverage must not render');
  assert.match(elements['#quantChartStatus'].textContent,/unavailable/i);
 }
 const validGap=context.openQuantChart();
 pending.at(-1).resolve(receipt('BN',{state:'stored_with_gaps',closed_minutes_expected:3,
  chart_minutes:[bar(),bar(first+120000)],latest_ist:'2026-12-14T09:17:00+05:30'}));await validGap;
 assert.match(elements['#quantChartStatus'].textContent,/2\/3 closed Upstox minutes.*Minute gaps remain/);
 elements['#quantChartPlot'].children[1].attrs.on.click();
 assert.equal(archive.at(-1)[0].symbol,'BN');
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        subprocess.run(["node","-e",script,js],check=True,timeout=15)


if __name__=="__main__":
    main()
