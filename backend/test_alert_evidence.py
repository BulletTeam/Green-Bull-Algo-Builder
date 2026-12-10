"""GB-04-13: alert triggers carry observed evidence; demo/stale data never fires; owner scope holds."""
import datetime as dt, json, math, os, shutil, subprocess, tempfile, threading, time, unittest, uuid
from pathlib import Path
import numpy as np

SRC = Path(__file__).resolve().parent.parent / 'builder/src_py'
DAY = 86400


class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.demo, self.last_age, self.price = False, 0, 150.0
        local_date = dt.datetime.now(dt.timezone(dt.timedelta(hours=5,minutes=30))).date()
        today = dt.datetime.combine(local_date,dt.time.min,dt.timezone.utc)
        def md_daily(sym):
            end = int(today.timestamp()) - self.last_age * DAY
            rows = [(end - (89 - i) * DAY, 100, 101, 99, 100.0 if i < 89 else self.price, 1000) for i in range(90)]
            return rows, self.demo, None
        self.sent = []
        ns = dict(os=os, json=json, math=math, dt=dt, uuid=uuid, threading=threading, time=time, np=np,
                  SECTOR_OF={'ABC': 'T'}, md_daily=md_daily, mdata_status=lambda: {'pref': 'yahoo'},
                  send_alert=lambda *a: self.sent.append(a), STORE=None)
        for f in ('84b_scanner.py', '84d_alerts_engine.py'):
            exec(compile((SRC / f).read_text(), f, 'exec'), ns)
        ns['ALERTS']['thread'] = True          # no background loop in tests
        ns['init_alerts'](self.tmp.name)
        self.ns = ns

    def tearDown(self):
        self.ns['ALERTS']['db'].close(); self.tmp.cleanup()

    def api(self, path, b=None, uid='u'):
        return self.ns['alerts_api'](path, b or {}, uid)

    def rule(self, uid='u'):
        return self.api('save', {'kind': 'price', 'symbol': 'ABC', 'cond': {'op': '>', 'value': 120}, 'notify': True}, uid)['id']

    def test_fire_has_evidence(self):
        self.rule()
        r = self.api('run')['results'][0]
        self.assertTrue(r['fired'])
        ev = self.api('events')['items'][0]['evidence']
        self.assertEqual(ev['rule']['cond'], {'op': '>', 'value': 120})
        self.assertEqual((ev['bars'], ev['bar_age_days'], ev['source'], ev['demo']), (90, 0, 'stored_daily', False))
        self.assertIn('150.00', ev['observation'])
        self.assertEqual(len(self.sent), 1)
        self.assertFalse(self.api('run')['results'][0]['fired'])   # no re-fire while condition stays true

    def test_demo_never_fires(self):
        self.demo = True
        self.rule()
        r = self.api('run')['results'][0]
        self.assertEqual((r['fired'], r['status']), (False, 'paused_demo'))
        self.assertEqual(self.api('events')['items'], [])

    def test_stale_data_never_fires(self):
        self.last_age = 20
        self.rule()
        r = self.api('run')['results'][0]
        self.assertFalse(r['fired'])
        self.assertEqual(r['status'], 'error')
        self.assertIn('stale', r['msg'])
        self.assertEqual(self.api('events')['items'], [])

    def test_owner_scope(self):
        self.rule('u')
        self.assertEqual(self.api('rules', uid='other')['items'], [])
        self.assertEqual(len(self.api('rules')['items']), 1)
        self.api('run', uid='other')                         # another owner's run never evaluates u's rule
        self.assertEqual(self.api('events')['items'], [])
        self.assertEqual(self.api('events', uid='other')['items'], [])
        self.assertTrue(self.api('run', uid='u')['results'][0]['fired'])
        self.assertEqual(self.api('events', uid='other')['items'], [])

    @unittest.skipUnless(shutil.which("node"), "Node required for the Builder Alerts UI contract")
    def test_triggered_evidence_is_visible_without_admin_reliability_route(self):
        self.rule()
        self.assertTrue(self.api("run")["results"][0]["fired"])
        self.assertFalse(self.api("run")["results"][0]["fired"])
        self.assertEqual(self.api("events",uid="other")["items"],[])
        ui=SRC.parent/"ui/js/89_alerts.js"
        fixture=json.dumps({"rules":self.api("rules"),"events":self.api("events")})
        result=subprocess.run([shutil.which("node"),"-e",r"""
const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
const data = JSON.parse(fs.readFileSync(0,'utf8'));
let tabs = []; const calls=[];
const h = (tag,attrs,...children) => ({
  tag, attrs, children,
  set innerHTML(_){this.children=[];},
  append(...nodes){this.children.push(...nodes);}
});
const root=h('root',{});
const c=vm.createContext({
  $:()=>root, h, panel:(title,...nodes)=>h('section',{},title,...nodes), UNI_CACHE:['ABC'], ptitle:h, kpi:h, ic:()=>'', tsFmt:x=>x, sevBadge:h,
  tabs:items=>{tabs=Array.from(items,([id])=>id);return h('tabs',{});},
  api:async path=>{
    calls.push(path);
    if(path==='/api/alerts/rules') return data.rules;
    if(path==='/api/alerts/events?limit=300') return data.events;
    throw Error('unexpected API call: '+path);
  }
});
const flush=()=>new Promise(resolve=>setImmediate(resolve));
vm.runInContext(fs.readFileSync(process.argv[2],'utf8'),c);
vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),c);
(async()=>{
  await vm.runInContext("AL.tab='trig'; renderAlerts()",c);
  await flush();
  assert.equal(data.events.items.length,1);
  assert.match(JSON.stringify(root),/150[.]00/);
  assert.equal(tabs.includes('pref'),true);
  await vm.runInContext("AL.tab='rel'; renderAlerts()",c);
  await flush();
  // The legacy tab may link to signed-in Desk, but must neither query
  // admin endpoints nor mount any controls for the private admin actions.
  assert.deepEqual(tabs,['active','trig','new','hist','pref','rel']);
  assert.deepEqual(calls,['/api/alerts/rules','/api/alerts/events?limit=300',
                          '/api/alerts/rules','/api/alerts/events?limit=300']);
  function descendants(n){ return n&&typeof n==='object'?[n,...n.children.flat(Infinity).flatMap(descendants)]:[]; }
  const [pointer]=descendants(root).filter(n=>n.tag==='section');
  assert.ok(pointer);
  assert.ok(!descendants(pointer).some(n=>n.tag==='button'||n.attrs?.on));
  const [link,...extra]=descendants(pointer).filter(n=>n.tag==='a');
  assert.equal(extra.length,0);
  assert.equal(link.attrs.href,'https://127.0.0.1:8443/');
  assert.equal(link.attrs.rel,'noopener');
})().catch(error=>{console.error(error);process.exitCode=1;});
""",str(ui),str(ui.with_name("89a_reliability_centre.js"))],input=fixture,text=True,capture_output=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_trigger_and_evidence_share_one_snapshot_and_outage_does_not_rearm(self):
        provider=self.ns["md_daily"]
        calls=[]
        def once(symbol):
            calls.append(symbol)
            return provider(symbol) if len(calls)==1 else ([],False,"unavailable")
        self.ns["md_daily"]=once
        self.rule()
        self.assertTrue(self.api("run")["results"][0]["fired"])
        self.assertEqual(calls,["ABC"])
        event,=self.api("events")["items"]
        self.assertEqual(event["evidence"]["bars"],90)
        self.assertEqual(event["evidence"]["bar_close"],"150.0")
        self.assertEqual(self.api("run")["results"][0]["status"],"error")
        self.ns["md_daily"]=provider
        self.assertFalse(self.api("run")["results"][0]["fired"])
        self.assertEqual([e["id"] for e in self.api("events")["items"]],[event["id"]])
        self.price=100
        self.assertFalse(self.api("run")["results"][0]["fired"])
        self.price=150
        self.assertTrue(self.api("run")["results"][0]["fired"])
        self.assertEqual(len(self.sent),2)

    def test_simultaneous_evaluations_commit_one_owner_event(self):
        from concurrent.futures import ThreadPoolExecutor
        provider=self.ns["md_daily"]
        gate=threading.Barrier(2,timeout=2)
        def sync_price(symbol):
            gate.wait()
            return provider(symbol)
        self.ns["md_daily"]=sync_price
        self.rule()
        with ThreadPoolExecutor(max_workers=2) as workers:
            results=list(workers.map(lambda _:self.api("run")["results"][0],range(2)))
        self.assertEqual(sum(bool(r["fired"]) for r in results),1)
        self.assertEqual(len(self.api("events")["items"]),1)
        self.assertEqual(self.api("events",uid="other")["items"],[])
        self.assertEqual(len(self.sent),1)

    def test_legacy_events_without_evidence_load(self):
        db = self.ns['ALERTS']['db']
        db.execute("INSERT INTO alert_events(user_id,rule_id,ts,kind,severity,title,body,read) VALUES('u','','t','system','info','x','',0)")
        db.commit()
        self.assertIsNone(self.api('events')['items'][0]['evidence'])


if __name__ == '__main__':
    unittest.main()
