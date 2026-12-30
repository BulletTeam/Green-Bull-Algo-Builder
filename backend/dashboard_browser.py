"""Real headless Chromium dashboard test with isolated TEST fixtures, no live broker calls."""
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import datetime as dt
from urllib.parse import urlparse, parse_qs
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parent.parent

# Evidence from synthetic fixtures only; no real account credentials.
VISUAL_DIR=ROOT/'visual-test-artifacts'

def capture_visual(page,profile,tab):
    """Viewport capture plus measurable layout findings for human review."""
    VISUAL_DIR.mkdir(parents=True,exist_ok=True)
    page.evaluate("() => document.fonts.ready")
    metrics=page.evaluate("""(tab) => {
        const root=document.getElementById('t-'+tab);
        const view=document.documentElement;
        const rect=root.getBoundingClientRect();
        const canvases=Array.from(root.querySelectorAll('canvas')).filter(c=>{
            const b=c.getBoundingClientRect();
            return b.width>0 && b.height>0 && getComputedStyle(c).visibility==='visible';
        });
        return {
            viewport_width: view.clientWidth,
            document_width: view.scrollWidth,
            horizontal_overflow_px: Math.max(0,view.scrollWidth-view.clientWidth),
            pane_width: Math.round(rect.width),
            pane_height: Math.round(rect.height),
            visible_canvases: canvases.length,
            empty_canvas_buffers: canvases.filter(c=>!c.width||!c.height).length,
            broken_images: Array.from(root.querySelectorAll('img')).filter(i=>i.complete&&!i.naturalWidth&&i.getBoundingClientRect().width>0).length
        };
    }""",tab)
    name=profile+'-'+tab
    page.screenshot(path=str(VISUAL_DIR/(name+'.png')),animations='disabled',timeout=10000)
    (VISUAL_DIR/(name+'.json')).write_text(json.dumps(metrics,indent=2)+'\n',encoding='utf-8')
    assert metrics['pane_width']>0 and metrics['pane_height']>0,(name,metrics)
    assert metrics['empty_canvas_buffers']==0,('empty visible canvas',name,metrics)
    print('VISUAL EVIDENCE:',name,metrics,flush=True)

def additional_viewports(browser,url,pages):
    """Fresh contexts: narrow touch phone and desktop, offline network only."""
    for profile,width,height,mobile in (('phone360',360,800,True),('desktop1280',1280,800,False)):
        context=browser.new_context(viewport={'width':width,'height':height},
                                    device_scale_factor=1,is_mobile=mobile,has_touch=mobile)
        try:
            page=context.new_page()
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.route('**/*',lambda route:route.continue_() if route.request.url.startswith(url) else route.abort())
            page.goto(url,wait_until='domcontentloaded')
            page.wait_for_function("META !== null && S !== null")
            # The intentional cold-launch overlay is not a navigation obstruction.
            expect(page.locator("#splash")).to_be_hidden(timeout=10000)
            for tab in pages:
                page.evaluate("(t)=>showTab(t)",tab)
                pane=page.locator('#t-'+tab)
                expect(pane).to_be_visible(timeout=10000)
                expect(page.locator('#gbQuickBar')).to_be_visible()
                assert 4<=page.locator('#gbQuickTabs button').count()<=5
                # Legacy global nav CSS must not turn shortcuts into fixed bottom/sidebar navigation.
                assert page.locator('#gbQuickTabs').get_attribute('role')=='navigation'
                if not mobile:
                    page.wait_for_function("""() => document.getElementById('side').getBoundingClientRect().top >= document.querySelector('header.top').getBoundingClientRect().bottom""")
                assert page.evaluate("""() => {
                    const q=document.getElementById('gbQuickTabs'), b=q.querySelector('button');
                    const r=b.getBoundingClientRect(), hit=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);
                    return getComputedStyle(q).position!=='fixed' && r.top>=0 && r.bottom<=innerHeight && !!hit && b.contains(hit);
                }"""),(profile,tab,'shortcut occluded')
                assert page.evaluate("()=>Array.from(document.querySelectorAll('#gbQuickTabs button')).every(b=>b.dataset.quickTab!==CUR_TAB && b.dataset.quickTab!=='tune' && document.getElementById('t-'+b.dataset.quickTab))")
                page.wait_for_function("(t)=>document.querySelector('#t-'+t).textContent.trim().length>0",arg=tab,timeout=10000)
                page.wait_for_timeout(180)
                capture_visual(page,profile,tab)
                assert 'Page failed:' not in pane.inner_text(),(profile,tab)
            assert not errors,(profile,errors)
        finally:
            context.close()

def main():
    os.environ.setdefault('PLAYWRIGHT_BROWSERS_PATH',str(Path.home()/'.cache/ms-playwright'))
    with tempfile.TemporaryDirectory() as home:
        os.environ.update(HOME=home, GB_HOME=home, GB_DATA_DIR=home)
        spec = importlib.util.spec_from_file_location('gb_browser', ROOT/'builder'/'algo_builder.py')
        gb = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = gb
        spec.loader.exec_module(gb)
        # Real SQLite history, explicitly test-only data; chart endpoint is production code.
        day = (dt.date(2026, 11, 30)-dt.date(1970,1,1)).days*1440
        with sqlite3.connect(Path(home)/'gb.db') as c:
            c.execute('CREATE TABLE bars(instr,t,o,h,l,c,v,PRIMARY KEY(instr,t)) WITHOUT ROWID')
            for inst in ('N50','BN'):
                c.executemany('INSERT INTO bars VALUES(?,?,?,?,?,?,?)',
                    [(inst,day+555+i,100+i,103+i,99+i,102+i if i%2 else 100+i,1000)
                     for i in range(75)])
        # A deliberately invalid options file proves the market-only loader never opens it.
        option_path=Path(home)/'gb_opt.db'
        option_path.write_bytes(b'not a database')
        loaded=gb.load_db(home,'N50',spot_only=True)
        assert len(loaded.t)==75 and not loaded.opt and not loaded.expiries
        assert option_path.read_bytes()==b'not a database'
        option_path.unlink()
        gb.DATA.update(D=loaded,src={'mode':'db','db_dir':home,'inst':'N50','name':'NIFTY 50','market_only':True})
        gb.BASE_TF=5
        gb.init_store(gb.app_data_dir(home))
        gb.init_alerts(gb.app_data_dir(home))
        gb.init_manual_paper(gb.app_data_dir(home))
        gb.profile_token=lambda *args:''
        gb.CHART_MAX_SECS=3
        gb.PAPER={'sess':None}
        gb._chart_clock=lambda now=None:now or dt.datetime(2026,12,1,1,55,tzinfo=dt.timezone(dt.timedelta(hours=5,minutes=30)))
        tick=gb.ticker_data()
        assert len([i for i in tick['items'] if i['ltp'] is not None])==2
        class Disconnect:
            def send_response(self,*a):pass
            def send_header(self,*a):pass
            def end_headers(self):raise BrokenPipeError()
        req=Disconnect()
        gb.Handler._send(req,200,'test')
        assert req.close_connection
        print('MOBILE RUNTIME PASS: option DB untouched, local ticker, broken pipe handled',flush=True)
        gb._chart_clock=lambda now=None:now or dt.datetime(2026,12,1,1,55,tzinfo=dt.timezone(dt.timedelta(hours=5,minutes=30)))
        assert gb._pick_feed('auto')=='db'
        assert len(gb.DBChartFeed('BN',{}).history(5))==75
        assert gb.DBChartFeed('SEN',{}).history(5)==[]
        assert gb._chart_meta('db',[day+555],5)['source']=='db'
        assert 'MARKET CLOSED' in gb._chart_meta('db',[day+555],5)['market_status']
        assert gb._agg([(day+555,100,110,99,float('nan'),0)],5)=={}
        assert list(gb._agg([(day+555,100,110,99,105,None)],5).values())[0]==[100,110,99,105,None]
        state={'portfolio':'error','scan':'empty'}
        gb.db_market_today=lambda:dt.date(2026,12,1)
        with sqlite3.connect(Path(home)/'gb_equity.db') as c:
            c.executescript("CREATE TABLE universe(isin TEXT PRIMARY KEY,symbol TEXT,active INTEGER); CREATE TABLE snapshots(isin,dataset,source,observed_on,payload); CREATE TABLE daily_bars(isin TEXT,day TEXT,source TEXT,open REAL,high REAL,low REAL,close REAL,volume REAL,PRIMARY KEY(isin,day,source)) WITHOUT ROWID;")
            c.executemany("INSERT INTO universe VALUES(?,?,1)",[(str(i),'TEST%04d'%i) for i in range(2640)])
            dates=[dt.date(2026,11,30)-dt.timedelta(days=i) for i in range(2200)]
            dates=[d.isoformat() for d in dates if d.weekday()<5]
            c.executemany("INSERT INTO daily_bars VALUES(?,?,?,?,?,?,?,?)",
                ((str(i),d,'yahoo',100+i+j*.01,102+i+j*.01,99+i+j*.01,101+i+j*.01,1000)
                 for i in range(100) for j,d in enumerate(dates)))
        import time
        started=time.monotonic()
        original=gb.db_market_open
        opens=[]
        def counted(*a):
            opens.append(a[1])
            return original(*a)
        gb.db_market_open=counted
        result=gb.scan({})
        elapsed=time.monotonic()-started
        assert result['universe_total']==2640 and result['history_symbols']==100 and result['eligible_symbols']==100 and result['total']==100, result
        assert opens==['gb_equity.db'], opens
        assert elapsed<15, elapsed
        cached=gb.scan({'signal':'BUY'})
        assert cached['cached'] and opens==['gb_equity.db']
        assert all(r['signal']=='BUY' for r in cached['rows'])
        result['rows'][0]['sym']='MUTATED'
        assert gb.scan({})['rows'][0]['sym']!='MUTATED'
        with sqlite3.connect(Path(home)/'gb_equity.db') as c:
            c.execute("UPDATE daily_bars SET close=close+.001 WHERE isin='0'")
        assert not gb.scan({})['cached']
        gb.db_market_open=original
        print('SCAN CACHE PASS: shared filter snapshot, mutation isolation, database invalidation',flush=True)
        src=gb.DATA['src']
        src['mobile_runtime']=True
        with sqlite3.connect(Path(home)/'gb_opt.db') as c:
            c.executescript("CREATE TABLE contracts(cid,instr,expiry,otype,strike,lot); CREATE TABLE obars(cid,t,o,h,l,c,PRIMARY KEY(cid,t)); CREATE TABLE ostate(cid,done);")
            c.execute("INSERT INTO contracts VALUES(1,'N50','2026-12-01','CE',100,25)")
            c.executemany("INSERT INTO obars VALUES(?,?,?,?,?,?)",[(1,day+555+j,1000,1100,900,1050) for j in range(75)])
        before=gb.DATA['D']
        try:
            gb.mobile_workspace_load(src,'N50','2026-10-01','2026-11-30','backtest')
            raise AssertionError('oversized window accepted')
        except ValueError:pass
        assert gb.DATA['D'] is before
        limit=gb.MOBILE_OPTION_LIMIT
        gb.MOBILE_OPTION_LIMIT=1
        try:
            gb.mobile_workspace_load(src,'N50','2026-11-30','2026-11-30','backtest')
            raise AssertionError('oversized option data accepted')
        except ValueError:pass
        finally:gb.MOBILE_OPTION_LIMIT=limit
        assert gb.DATA['D'] is before and gb.DATA['src']['market_only']
        workspace=gb.mobile_workspace_load(src,'N50','2026-11-30','2026-11-30','backtest')
        assert len(workspace.opt)==1 and not gb.DATA['src']['market_only']
        gb.mobile_workspace_load(gb.DATA['src'],'N50','2026-11-30','2026-11-30','market')
        assert not gb.DATA['D'].opt and gb.DATA['src']['market_only']
        print('BOUNDED WORKSPACE PASS: date and row caps, failed load preserved, release to market mode',flush=True)
        # Use production HTTP endpoints, with the isolated real SQLite fixture.
        import urllib.request
        import urllib.error
        actual=gb.ThreadingHTTPServer(('127.0.0.1',0),gb.Handler)
        threading.Thread(target=actual.serve_forever,daemon=True).start()
        def call(path,body=None):
            url='http://127.0.0.1:%d'%actual.server_port+path
            req=urllib.request.Request(url,data=json.dumps(body).encode() if body is not None else None,
                  headers={'Content-Type':'application/json','Origin':'http://127.0.0.1:%d'%actual.server_port})
            try:
                with urllib.request.urlopen(req,timeout=10) as r:
                    return r.status,json.load(r)
            except urllib.error.HTTPError as e:
                return e.code,json.load(e)
        try:
            code,r=call('/api/start',{'kind':'run','settings':gb.default_settings()})
            assert code==409 and r.get('error'),r
            code,r=call('/api/load',{'inst':'N50','from':'2026-11-30','to':'2026-11-30','workspace':'backtest'})
            assert code==200 and r['info']['contracts']==1 and not r['info']['market_only'],r
            settings=gb.default_settings()
            settings['general']['tf']=5
            code,r=call('/api/start',{'kind':'run','settings':settings})
            assert code==200 and r.get('id'),r
            deadline=time.monotonic()+10
            while time.monotonic()<deadline:
                code,job=call('/api/job?id='+r['id'])
                if job.get('status') in ('done','error'):break
                time.sleep(.05)
            assert job.get('status')=='done' and 'stats' in job['result'],job
            code,r=call('/api/start',{'kind':'multi','settings':settings})
            assert code==409,r
            # Seed the actual source cache to prove workspace release clears references.
            gb.SRC_CACHE['D']=gb.DATA['D']
            code,r=call('/api/load',{'inst':'N50','from':'2026-11-30','to':'2026-11-30','workspace':'market'})
            assert code==200 and r['info']['market_only'] and r['info']['contracts']==0,r
            assert not gb.SRC_CACHE and not gb.ADV_CACHE
            code,manifest=call('/app.webmanifest')
            assert code==200 and manifest['display']=='standalone' and len(manifest['icons'])==2
            code,status=call('/api/app/status')
            assert code==200 and status['local_only'] and not status['live_orders_enabled'] and not status['live_connection_verified']
            gb.db_refresh_universe()
            # TEST0999 exists in the universe but has no local candles.
            uid=gb.get_current_user()
            before=len(gb._q("SELECT id FROM mp_orders WHERE user_id=?",(uid,)))
            code,quote=call('/api/pm/quote',{'sym':'TEST0999'})
            assert code==200 and quote['ok'] is False and quote['ltp'] is None,quote
            code,order=call('/api/pm/order',{'sym':'TEST0999','side':'BUY','otype':'MARKET','product':'MIS','qty':1})
            assert code==200 and order['ok'] is False,order
            assert len(gb._q("SELECT id FROM mp_orders WHERE user_id=?",(uid,)))==before
            print('PAPER MISSING PRICE PASS: no quote, no order inserted',flush=True)
            code,r=call('/api/pm/reset?capital=1')
            assert code==405,r
            code,r=call('/api/mkt/source?pref=demo')
            assert code==405,r
            for origin,host in [('https://evil.invalid',None),(None,'evil.invalid')]:
                hdr={'Content-Type':'application/json'}
                if origin:hdr['Origin']=origin
                if host:hdr['Host']=host
                req=urllib.request.Request('http://127.0.0.1:%d/api/pm/reset'%actual.server_port,data=b'{"capital":1}',headers=hdr)
                try:
                    urllib.request.urlopen(req,timeout=5)
                    raise AssertionError('foreign request accepted')
                except urllib.error.HTTPError as exc:assert exc.code==403,exc.code
            print('LOCAL API GUARD PASS: GET mutations and foreign origin/host denied',flush=True)
            for n in (192,512):
                with urllib.request.urlopen('http://127.0.0.1:%d/app-icon-%d.png'%(actual.server_port,n),timeout=10) as r:
                    png=r.read()
                    assert png[:8]==bytes([137,80,78,71,13,10,26,10])
                    assert int.from_bytes(png[16:20],'big')==n and int.from_bytes(png[20:24],'big')==n
            with urllib.request.urlopen('http://127.0.0.1:%d/app-sw.js'%actual.server_port,timeout=10) as r:
                sw=r.read()
                assert b'cache:' in sw and b'caches.open' not in sw and b'503' in sw
            print('LOCAL APP HTTP PASS: manifest, icon dimensions, no-cache service worker, live orders disabled',flush=True)
            print('BOUNDED BACKTEST HTTP PASS: actual start/job result and cache release; multi blocked',flush=True)
        finally:
            actual.shutdown()
            actual.server_close()
        print('SCANNER LARGE UNIVERSE PASS: 2640 symbols, 100 histories, one DB connection, %.3f seconds'%elapsed,flush=True)
        meta={'sources':gb.SOURCES,'ops':gb.OPS,'defaults':gb.default_settings(),
              'case':gb.default_case(1),'slot':gb.slot(),'case_templates':gb.case_templates(),
              'info':{'base':5,'name':'NIFTY 50','inst':'N50','spot_from':'2026-11-30','spot_to':'2026-11-30','spot_days':1,'expiries':[],'contracts':0},
              'sell':{'templates':gb.sell_templates(),'defaults':gb.sell_defaults()},
              'datasets':None,'presets':{'builtin':{},'user':{}},'vault':{'items':[],'folders':[]},'vault_dir':''}
        class Fixture(gb.Handler):
            def log_message(self,*args): pass
            def do_GET(self):
                path=urlparse(self.path).path
                if path=='/':return self._send(200,gb.HTML,'text/html')
                if path=='/api/meta':return super().do_GET()
                if path=='/api/chart/stream':return gb.chart_stream(self,parse_qs(urlparse(self.path).query))
                if path=='/api/data-center/status':return self._json({'metrics':{'stocks_with_prices':0,'active_stocks':1,'equity_candles':0},'running':False})
                if path=='/api/ticker':return super().do_GET()
                if path=='/api/paper/status':return self._json({'status':'idle'})
                return self._json({'items':[]})
            def do_POST(self):
                path=urlparse(self.path).path
                self.rfile.read(int(self.headers.get('Content-Length',0)))
                if path=='/api/mkt/portfolio':
                    if state['portfolio']=='error':return self._json({'error':'Portfolio price unavailable: TEST'},500)
                    if state['portfolio']=='empty':return self._json({'empty':True})
                    return self._json({'value':12345.0,'day':-100.0,'pnl_pct':1.2,'demo':False})
                if path=='/api/mkt/global':
                    return self._json({'items':[{'sym':'^NSEI','ltp':123.0,'pct':1.0,'spark':[120,123],'source':'db','asof':'2026-11-30','demo':False}]})
                if path=='/api/mkt/scan':
                    if state['scan']=='real':
                        return self._json(gb.mkt_api('scan',{},'fixture'))
                    return self._json({'total':0,'universe_total':1,'errors':['No verified local stock history'], 'rows':[]})
                return self._json({'items':[],'cfg':'fixture'})
        srv=gb.ThreadingHTTPServer(('127.0.0.1',0),Fixture)
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(headless=True)
                page=browser.new_page(viewport={'width':390,'height':844},device_scale_factor=2,is_mobile=True,has_touch=True)
                errors=[]
                page.on('pageerror',lambda e:errors.append(str(e)))
                page.route('**/*',lambda route:route.continue_() if route.request.url.startswith('http://127.0.0.1:') else route.abort())
                page.goto('http://127.0.0.1:%d/'%srv.server_port,wait_until='domcontentloaded')
                home=page.locator('#t-home')
                expect(home.get_by_text('MARKET ONLY · Option history not loaded · Load bounded backtest in Data Manager',exact=True)).to_be_visible(timeout=20000)
                expect(home.get_by_text('Portfolio price unavailable: TEST',exact=True)).to_be_visible(timeout=20000)
                expect(home.get_by_text('No verified local stock history',exact=False).first).to_be_visible()
                expect(home.locator('.chart-asof')).to_contain_text('2026-11-30')
                expect(home.locator('.chart-asof')).to_contain_text('MARKET CLOSED')
                expect(home.locator('.lcard .lbadge').nth(2)).to_have_text('DB')
                expect(home.locator('.chart-empty')).to_be_hidden()
                page.wait_for_function("""() => {
                    const c=document.querySelector('#t-home .lbox canvas');
                    if(!c || !c.width || !c.height)return false;
                    const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
                    let n=0; for(let i=0;i<d.length;i+=4)if(d[i+1]>140&&d[i]<90&&d[i+3]>0)n++;
                    return n>30;
                }""")
                assert '₹NaN' not in home.inner_text()
                expect(home.get_by_text('Local equity coverage:',exact=False)).to_be_visible()
                state['portfolio']='valid'
                page.evaluate('renderHome()')
                expect(home.get_by_text('Last stored session · not live',exact=True)).to_be_visible()
                assert '12,345' in home.inner_text()
                state['portfolio']='empty'
                page.evaluate('renderHome()')
                expect(home.get_by_text('No holdings',exact=True)).to_be_visible()
                assert '₹NaN' not in home.inner_text()
                state['scan']='real'
                page.evaluate("showTab('scan')")
                scanner=page.locator('#t-scan')
                expect(scanner.get_by_text('Scanned 100 · Eligible 100 / 2640',exact=False)).to_be_visible(timeout=20000)
                expect(scanner.locator('tbody tr')).to_have_count(25)
                expect(scanner.get_by_text('1–25 / 100 stocks',exact=True)).to_be_visible()
                scanner.get_by_role('button',name='Next',exact=True).click()
                expect(scanner.get_by_text('26–50 / 100 stocks',exact=True)).to_be_visible()
                expect(scanner.locator('tbody tr')).to_have_count(25)
                assert not errors, errors
                page.screenshot(path=str(ROOT/'dashboard-browser-test.png'),full_page=True)
                browser.close()
        finally:
            srv.shutdown()
            srv.server_close()
        print('DASHBOARD MOBILE CHROMIUM PASS: actual canvas pixels, closed market, stale/missing/valid portfolio and coverage')
        # Real handlers for the complete navigation pass; external news and global feed
        # are explicitly unavailable in the offline CI fixture.
        gb.PAPER={'sess':None,'thread':None,'stop':False}
        gb.mkt_global=lambda:{'items':[],'demo':False,'error':'External market feed disabled in offline test'}
        gb.mkt_news=lambda *a:{'items':[],'demo':False,'error':'External news disabled in offline test'}
        actual=gb.ThreadingHTTPServer(('127.0.0.1',0),gb.Handler)
        threading.Thread(target=actual.serve_forever,daemon=True).start()
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(headless=True)
                page=browser.new_page(viewport={'width':390,'height':844},device_scale_factor=2,is_mobile=True,has_touch=True)
                errors=[]
                page.on('pageerror',lambda e:errors.append(str(e)))
                page.route('**/*',lambda route:route.continue_() if route.request.url.startswith('http://127.0.0.1:') else route.abort())
                url='http://127.0.0.1:%d/'%actual.server_port
                catalog_requests=[]
                page.on('request',lambda req:catalog_requests.append(req.method)
                        if urlparse(req.url).path=='/api/mkt/universe' else None)
                page.goto(url,wait_until='domcontentloaded')
                page.wait_for_function("META !== null && S !== null")
                expect(page.locator('#splash')).to_be_hidden(timeout=10000)
                page.wait_for_function("gbUniverseCache?.symbols?.includes('TEST0000')")
                assert catalog_requests==['GET'],catalog_requests
                chart_shortcut=page.locator('#gbQuickTabs [data-quick-tab=mchart]')
                chart_shortcut.click()
                expect(page.locator('#t-mchart select').first.locator('option[value=TEST0000]')).to_have_count(1)
                assert catalog_requests==['GET'],catalog_requests
                page.evaluate("""()=>{
                    const scope=gbCatalogScope;
                    gbUniverseCache.expires=Date.now()-1;
                    gbSyncUniverseScope();
                    if(gbUniverseCache||UNI_CACHE)throw Error('Expired catalog retained');
                    if(gbCatalogScope!==scope)throw Error('Unexpected data scope change');
                }""")
                page.evaluate("showTab('home')")
                print('CATALOG WARM NAV PASS: one bounded stored catalog GET, shared with actual shortcut and evicted at expiry',flush=True)
                page.evaluate("navigator.serviceWorker.ready")
                page.evaluate("openAppPanel()")
                expect(page.locator('#app-panel')).to_contain_text('Real order execution: DISABLED',timeout=10000)
                page.locator('#app-panel').get_by_role('button',name='Close',exact=True).click()
                assert page.evaluate("caches.keys().then(k=>k.length)")==0
                print('LOCAL APP BROWSER PASS: worker registered, no CacheStorage, status panel',flush=True)
                # Reporting-only counts: one trade per result, including baskets and missing evidence.
                counts=page.evaluate("""() => {
                  const positive={state:'volume_observed_depth_unknown',volume:100};
                  const zero={state:'zero_volume',volume:0};
                  const trades=[{liquidity:positive,exit_details:[{},{}],net:123},{liquidity:zero,net:-5},{net:40},
                    {basket:true,legs:[{liquidity:positive},{liquidity:positive}]},
                    {basket:true,legs:[{liquidity:positive},{liquidity:zero}]},
                    {basket:true,legs:[{liquidity:positive},{}]},
                    {basket:true,legs:[]},{liquidity:{state:'volume_observed_depth_unknown',volume:0}}];
                  const snapshot=JSON.stringify(trades);
                  const result=tradeLiquidityCounts(trades);
                  if(JSON.stringify(trades)!==snapshot)throw Error('Report mutated trades');
                  const box=renderTradeLiquiditySummary(trades);box.id='liq-count-fixture';document.body.append(box);
                  return result;
                }""")
                assert counts=={'total':8,'observed':2,'zero':2,'unknown':4},counts
                summary=page.locator('#liq-count-fixture')
                expect(summary).to_contain_text('Total trades')
                expect(summary).to_contain_text('No trades removed')
                expect(summary.locator('.kpi b')).to_have_text(['8','2','2','4'])
                page.evaluate("document.querySelector('#liq-count-fixture').remove()")
                # Exercise the actual detail renderer with synthetic per-event evidence.
                page.evaluate("""() => {
                  const ev={volume:100,oi:200,candle_time:'09:15',contract_lot_size:65,state:'volume_observed_depth_unknown',estimated_entry_slippage:65};
                  const ex={...ev,volume:50,candle_time:'09:20',estimated_entry_slippage:32.5};
                  const t={side:'BUY CE 24000',expiry:'2026-12-10',in:'09:16',out:'09:22',entry:100,exit:110,lots:2,lot_size:65,qty:130,liquidity:ev,
                    exit_details:[{kind:'exit',time:'09:21',price:108,lots:1,quantity:65,liquidity:ex},{kind:'mark',time:'09:22',price:112,lots:1,quantity:65,liquidity:null}]};
                  const box=tradeLiquidityDetails(t);box.id='liq-fixture';document.body.append(box);
                }""")
                detail=page.locator('#liq-fixture tbody tr')
                expect(detail).to_have_count(3)
                expect(detail.nth(0)).to_contain_text('09:16')
                expect(detail.nth(0)).to_contain_text('130')
                expect(detail.nth(0)).to_contain_text('100 @ 09:15')
                expect(detail.nth(1)).to_contain_text('50 @ 09:20')
                expect(detail.nth(2)).to_contain_text('MTM (not exit)')
                expect(detail.nth(2)).to_contain_text('Unknown')
                page.evaluate("""() => {
                  const l={act:'SELL',opt:'PE',strike:24000,expiry:'2026-12-17',in:'09:16',out:'09:21',entry:100,exit:90,lots:1,lot_size:50,qty:50,liquidity:null,exit_liquidity:{volume:0,state:'zero_volume'}};
                  const box=tradeLiquidityDetails({basket:true,legs:[l]});box.id='liq-basket-fixture';document.body.append(box);
                }""")
                basket=page.locator('#liq-basket-fixture tbody tr')
                expect(basket).to_have_count(2)
                expect(basket.nth(0)).to_contain_text('2026-12-17')
                expect(basket.nth(1)).to_contain_text('Zero volume')
                page.evaluate("document.querySelector('#liq-fixture').remove();document.querySelector('#liq-basket-fixture').remove()")
                print('TRADE DETAILS PASS: per-event and basket quantity/liquidity evidence',flush=True)
                pages=page.evaluate("PAGES.map(p=>p[0])")
                assert set(pages)=={'home','scan','stock','mchart','intel','sai','fund','pf','pfa','build','res','paper','pre','data','alerts','profile','settings'} and len(pages)==17, pages
                assert page.locator('#t-ai').count()==0 and page.locator('#t-tune').count()==0
                for tab in pages:
                    page.evaluate("(t)=>showTab(t)",tab)
                    pane=page.locator('#t-'+tab)
                    expect(pane).to_be_visible(timeout=10000)
                    page.wait_for_function("(t)=>document.querySelector('#t-'+t).textContent.trim().length>0",arg=tab,timeout=10000)
                    page.wait_for_timeout(180)
                    assert 'Page failed:' not in pane.inner_text(),(tab,pane.inner_text()[:400])
                    if tab=='sai':
                        # Exercise the advisor inside the only GB AI page, not the removed legacy tab.
                        expect(pane.get_by_text('স্ট্র্যাটেজি অ্যাডভাইজার',exact=True)).to_be_visible()
                        pane.get_by_text('স্ট্র্যাটেজি অ্যাডভাইজার',exact=True).click()
                        assistant=pane.get_by_role('button',name='GB AI-কে জিজ্ঞাসা করুন',exact=True)
                        expect(assistant).to_have_count(1)
                        expect(pane.get_by_text('Advisor v3',exact=False)).to_have_count(0)
                        expect(pane.get_by_text('অ্যাডভাইজারকে বলুন',exact=False)).to_have_count(0)
                        expect(pane.get_by_role('button',name='🧠 বিশ্লেষণ চালান',exact=True)).to_have_count(0)
                        page.evaluate("""() => {
                            S.cases[0].on=true; AIV4.res=null; renderScreenAI();
                        }""")
                        expect(pane.get_by_role('button',name='বিশ্লেষণ চালান',exact=True)).to_have_count(1)
                        explain=pane.get_by_role('button',name='যাচাইয়ের ফল বুঝুন',exact=True)
                        explain.click()
                        expect(pane.get_by_text('আগে Strategy Research চালান।',exact=True)).to_be_visible()
                        page.evaluate("""() => {
                            AIV4.res={engine:'GB-QAI v4',promotion_gate:{status:'SANDBOX',message:'V4 evidence fixture'},quant:{dsr:{dsr:0.5}}};
                            AIV4.signature=advisorSignature(); AIV4.dataset=META;
                        }""")
                        copilot_calls=[]
                        page.route('**/api/copilot',lambda route:(copilot_calls.append(route.request.url),route.abort()))
                        explain.click()
                        expect(pane.get_by_text('V4 evidence fixture',exact=True)).to_be_visible()
                        # Editing constraints invalidates both detailed evidence and
                        # any explanation already displayed from that result.
                        constraints=pane.locator('textarea').first
                        constraints.fill('fixture constraint changed')
                        expect(pane.get_by_text('V4 evidence fixture',exact=True)).to_have_count(0)
                        expect(pane.get_by_text('Settings changed. Run Strategy Research again.',exact=True)).to_be_visible()
                        page.evaluate("""() => {
                            AIV4.req=''; AIV4.res={promotion_gate:{status:'SANDBOX',message:'Old case evidence fixture'}};
                            AIV4.signature=advisorSignature(); AIV4.dataset=META;
                            S.cases[0].name='Changed draft'; renderScreenAI();
                        }""")
                        expect(pane.get_by_text('Settings changed. Run again to see current evidence.',exact=True)).to_be_visible()
                        explain.click()
                        expect(pane.get_by_text('Old case evidence fixture',exact=True)).to_have_count(0)
                        expect(pane.get_by_text('Settings changed. Run Strategy Research again.',exact=True)).to_be_visible()
                        # Actual case selection must also fence an otherwise
                        # unchanged draft; return to the original case list after.
                        next_case=page.evaluate("""() => {
                            const copy=JSON.parse(JSON.stringify(S.cases[0]));
                            copy.name='Other fixture case'; copy.on=true; S.cases.push(copy);
                            AIOPT.case=0;
                            AIV4.res={promotion_gate:{status:'SANDBOX',message:'Earlier selected case fixture'}};
                            AIV4.signature=advisorSignature(); AIV4.dataset=META;
                            renderScreenAI(); return S.cases.length-1;
                        }""")
                        pane.locator('select').first.select_option(str(next_case))
                        expect(pane.get_by_text('Settings changed. Run again to see current evidence.',exact=True)).to_be_visible()
                        explain.click()
                        expect(pane.get_by_text('Earlier selected case fixture',exact=True)).to_have_count(0)
                        expect(pane.get_by_text('Settings changed. Run Strategy Research again.',exact=True)).to_be_visible()
                        page.evaluate("S.cases.pop(); AIOPT.case=0; AIV4.res=null; renderScreenAI()")
                        assert copilot_calls==[]
                        page.unroute('**/api/copilot')
                        assistant.click()
                        expect(page.locator('#omni')).to_be_visible()
                        page.evaluate("closeOmniAI()")
                        page.evaluate("AIV4.res=null; GBAI.sub='chat'; renderScreenAI()")
                    if tab=='paper':
                        expect(pane.get_by_text('Quote unavailable:',exact=False)).to_be_visible(timeout=10000)
                        expect(pane.locator('.tick2 .btn.full')).to_be_disabled()
                    capture_visual(page,'phone390',tab)
                    print('NAVIGATION PAGE PASS:',tab,flush=True)
                # Exercise real local HTTP order lifecycle with synthetic daily prices.
                original_quote, original_now, original_sectors = gb.md_daily, gb._now, gb.SECTOR_OF
                gb.SECTOR_OF={'PAPERTEST':'Fixture'}
                gb._now=lambda:'2026-12-02T09:00:00'
                quote=[100]
                gb.md_daily=lambda sym: ([(1796083200,quote[0],quote[0],quote[0],quote[0],100)],False,None)
                try:
                    def paper_post(action, body):
                        response=page.request.post(url+'api/pm/'+action,data=body,headers={'Origin':url.rstrip('/'),'Content-Type':'application/json'})
                        return response.json()
                    order={'sym':'PAPERTEST','side':'BUY','qty':1,'product':'CNC','otype':'LIMIT','price':100,'request_id':'browser-cancel-0001'}
                    pending=paper_post('order',order)
                    assert pending['ok'] and pending['order']['status']=='OPEN',pending
                    assert paper_post('cancel',{'id':pending['order']['id']})['status']=='CANCELLED'
                    assert paper_post('cancel',{'id':pending['order']['id']})['ok']
                    assert not paper_post('cancel',{'id':'missing'})['ok']
                    order.update(otype='MARKET',request_id='browser-market-0001')
                    filled=paper_post('order',order)
                    assert filled['ok'] and filled['order']['status']=='FILLED',filled
                    assert paper_post('order',order)==filled
                    assert not paper_post('cancel',{'id':filled['order']['id']})['ok']
                    quote[0]=110
                    assert paper_post('close',{'sym':'PAPERTEST','product':'CNC'})['ok']
                    ledger=paper_post('status',{})
                    assert not ledger['positions'] and ledger['accounting']['complete'],ledger
                    assert len(ledger['trades'])==1 and len(ledger['orders'])==2
                    assert page.request.get(url+'api/pm/order').status==405
                    print('PAPER HTTP PASS: cancel, fill, replay, close, accounting, POST-only',flush=True)
                finally:
                    gb.md_daily, gb._now, gb.SECTOR_OF=original_quote,original_now,original_sectors
                page.evaluate("location.hash='scan'")
                expect(page.locator('#t-scan')).to_be_visible(timeout=5000)
                assert not errors,errors
                # The shortcut is real navigation, not a second strategy instance.
                page.evaluate("showTab('res')")
                expect(page.locator('#gbQuickTabs button[data-quick-tab="build"]')).to_be_visible()
                expect(page.locator('#gbComparison')).to_have_count(1)
                assert page.locator('#t-tune').count()==0
                page.evaluate("showTab('tune')")
                expect(page.locator('#t-res')).to_be_visible()
                draft_before=page.evaluate("JSON.stringify(S)")
                result_before=page.locator('#t-res').inner_text()
                page.locator('#gbQuickTabs button[data-quick-tab="build"]').click()
                expect(page.locator('#t-build')).to_be_visible()
                assert page.evaluate("JSON.stringify(S)")==draft_before
                page.locator('#gbQuickTabs button[data-quick-tab="res"]').click()
                expect(page.locator('#t-res')).to_be_visible()
                assert page.locator('#t-res').inner_text()==result_before
                print('CONTEXTUAL SHORTCUT PASS: backtest to Builder and back without resetting draft/results',flush=True)
                print('ALL 17 PAGE NAVIGATION PASS: actual local handlers; external feeds unavailable',flush=True)
                page.close()
                additional_viewports(browser,url,pages)
                browser.close()
        finally:
            actual.shutdown()
            actual.server_close()

if __name__=='__main__':
    main()
