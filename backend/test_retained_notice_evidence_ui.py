"""Node-executed exact recorded retained-index notice display only."""
from pathlib import Path
import ast, shutil, subprocess
import unittest

class RetainedNoticeEvidenceUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"),"Node required for recorded notice evidence presentation")
    def test_recorded_producer_shape_and_fallback(self):
        root=Path(__file__).parent/"gb_backend/web/desk"
        source=(root/"client.py").read_text()
        script=next(ast.literal_eval(x.value) for x in ast.parse(source).body if isinstance(x,ast.Assign)
                    and any(getattr(t,"id",None)=="NOTICE_LINE_JS" for t in x.targets))
        self.assertIn("retainedNoticeEvidenceLines(item)",source.split('function renderNotification(item,gen)',1)[1].split('async function loadNotifications',1)[0])
        shell=(root/"quant_lab_shell.py").read_text()
        self.assertIn("retainedNoticeEvidenceLines(item)",shell.split('const quantAlerts=(()=>{',1)[1].split('async function load(more=false)',1)[0])
        scenario=r"""
const assert=require('node:assert/strict');
const when='2024-07-09T09:20:00+05:30',bucket=Math.floor(Date.parse(when)/300000);
const notice={
 event_id:'stress_retained_index:N50:observed_excursion:'+bucket+':down:warning',
 category:'market',execution_mode:'informational',severity:'warning',run_id:null,
 message:'Nifty 50 benchmark down observed_excursion: -0.7500% / 5 minute(s), threshold 0.75%; 6/6 stored closed minutes, 2024-07-09 09:20 IST. Upstox provider-final; alert only, market-wide and account risk unverified.',
 recorded_at:'2024-07-09T09:21:06+05:30',read_at:null
};
const r=retainedIndexNoticeEvidence(notice);assert.equal(r.state,'recorded');assert.equal(r.instrument,'N50');
assert.equal(r.change,'-0.7500');assert.equal(r.observed,6);assert.equal(r.threshold,'0.75');
const lines=retainedNoticeEvidenceLines(notice);assert.ok(lines.some(x=>x.includes('not independent trigger verification')));
assert.ok(lines.some(x=>x.includes('Stored closed minutes 6/6')));assert.ok(lines.includes('Market-wide and account risk unverified.'));
assert.ok(lines.includes('Alert only; protective action not evidenced.'));
const critical={...notice,event_id:'stress_retained_index:BN:observed_opening_gap:'+bucket+':up:critical',severity:'critical',
 message:'Nifty Bank banking sector up observed_opening_gap: 1.5000% / 1 minute(s), threshold 1.50%; 6/6 stored closed minutes, 2024-07-09 09:20 IST. Upstox provider-final; alert only, market-wide and account risk unverified.'};
assert.equal(retainedIndexNoticeEvidence(critical).state,'recorded');
for(const patch of [
 {event_id:notice.event_id.replace(':N50:',':BN:')},{event_id:notice.event_id.replace(':'+bucket+':',':'+(bucket+1)+':')},
 {severity:'critical'},{execution_mode:'paper'},{category:'system'},{run_id:'other'},
 {message:notice.message.replace('6/6','5/6')},{message:notice.message.replace('6/6','5/5')},
 {message:notice.message.replace('09:20','09:21')},{message:notice.message.replace('-0.7500','0.7500')},
 {message:notice.message.replace('-0.7500','-0.1000')},{message:notice.message.replace('0.75%;','25%;')},
 {message:notice.message.replace('Upstox provider-final','Verified live feed')},
 {message:notice.message+' fabricated extra'},{recorded_at:'2024-07-09T09:20:59+05:30'}
]){
 const changed={...notice,...patch};assert.equal(retainedIndexNoticeEvidence(changed).state,'unavailable');
 assert.deepEqual(retainedNoticeEvidenceLines(changed),['Structured retained-index notice fields inconsistent; raw message only.']);
}
assert.equal(retainedIndexNoticeEvidence({...notice,event_id:'guardian:incident'}),null);
assert.deepEqual(retainedNoticeEvidenceLines({...notice,event_id:'guardian:incident'}),['Structured trigger evidence unavailable in this notice view; raw message only.']);
assert.deepEqual(retainedNoticeEvidenceLines({...notice,event_id:'ordinary',severity:'info'}),[]);
console.log('Exact retained-index recorded notice UI PASS');
"""
        syntax=subprocess.run(["node","--check","-"],input=script,text=True,capture_output=True,timeout=15)
        self.assertEqual(syntax.returncode,0,syntax.stderr)
        completed=subprocess.run(["node","-"],input=script+scenario,text=True,capture_output=True,timeout=15)
        self.assertEqual(completed.returncode,0,completed.stderr)
