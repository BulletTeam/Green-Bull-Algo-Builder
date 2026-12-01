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
            c.execute('CREATE TABLE bars(instr,t,o,h,l,c,v)')
            for inst in ('N50','BN'):
                c.executemany('INSERT INTO bars VALUES(?,?,?,?,?,?,?)',
                    [(inst,day+555+i,100+i,103+i,99+i,102+i if i%2 else 100+i,1000)
                     for i in range(75)])
        gb.DATA.update(D=object(),src={'mode':'db','db_dir':home,'inst':'N50'})
        gb.BASE_TF=5
        gb.profile_token=lambda *args:''
        gb.CHART_MAX_SECS=3
        gb.PAPER={'sess':None}
        gb._chart_clock=lambda now=None:now or dt.datetime(2026,12,1,1,55,tzinfo=dt.timezone(dt.timedelta(hours=5,minutes=30)))
        assert gb._pick_feed('auto')=='db'
        assert len(gb.DBChartFeed('BN',{}).history(5))==75
        assert gb.DBChartFeed('SEN',{}).history(5)==[]
        assert gb._chart_meta('db',[day+555],5)['source']=='db'
        assert 'MARKET CLOSED' in gb._chart_meta('db',[day+555],5)['market_status']
        assert gb._agg([(day+555,100,110,99,float('nan'),0)],5)=={}
        assert list(gb._agg([(day+555,100,110,99,105,None)],5).values())[0]==[100,110,99,105,None]
        state={'portfolio':'error'}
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
                if path=='/api/meta':return self._json(meta)
                if path=='/api/chart/stream':return gb.chart_stream(self,parse_qs(urlparse(self.path).query))
                if path=='/api/data-center/status':return self._json({'metrics':{'stocks_with_prices':0,'active_stocks':1,'equity_candles':0},'running':False})
                if path=='/api/ticker':return self._json({'items':[]})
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
                assert not errors, errors
                page.screenshot(path=str(ROOT/'dashboard-browser-test.png'),full_page=True)
                browser.close()
        finally:
            srv.shutdown()
            srv.server_close()
        print('DASHBOARD MOBILE CHROMIUM PASS: actual canvas pixels, closed market, stale/missing/valid portfolio and coverage')

if __name__=='__main__':
    main()
