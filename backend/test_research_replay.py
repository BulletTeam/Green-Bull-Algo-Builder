"""Regression of the historical clock, independent of current feeds or orders."""
import hashlib
import json
import unittest
from dataclasses import FrozenInstanceError

from gb_backend.ai.research_replay import Observation, ReplayClock, reopen_checkpoint


def at(minute):
    return f'2026-12-01T09:{minute:02d}:00+05:30'


def observation(minute, *, acquired=None, effective=None, verified=True, value=100):
    payload=json.dumps({'close':value},sort_keys=True).encode()
    return Observation(at(minute),at(acquired) if acquired is not None else None,
                       at(effective) if effective is not None else None,payload,
                       hashlib.sha256(payload).hexdigest(),
                       'calendar-v1' if verified else '', 'coverage-v1' if verified else '',verified)


class ResearchReplayTests(unittest.TestCase):
    def setUp(self):
        self.early=observation(15,acquired=15,effective=15)
        self.late=observation(16,acquired=19,effective=18,value=110)
        self.unknown=observation(17,verified=False,value=200)
        self.clock=ReplayClock((('price',(self.early,self.late)),('facts',(self.unknown,)),('empty',())),at(15))

    def test_linked_panels_no_lookahead_and_explicit_states(self):
        start=self.clock.frame()
        self.assertIs(start['price']['observation'],self.early)
        self.assertTrue(start['price']['point_in_time_verified'])
        self.assertEqual(start['facts']['status'],'missing')
        self.assertEqual(start['empty']['status'],'missing')
        middle=self.clock.seek(at(18)).frame(max_age_seconds=30)
        self.assertIs(middle['price']['observation'],self.early)
        self.assertEqual(middle['price']['status'],'stale')
        self.assertFalse(middle['price']['point_in_time_verified'])
        self.assertEqual(middle['facts']['status'],'unverified')
        self.assertFalse(middle['facts']['point_in_time_verified'])
        end=self.clock.seek(at(19)).frame()
        self.assertIs(end['price']['observation'],self.late)
        self.assertTrue(end['price']['point_in_time_verified'])
        self.assertTrue(all(x['mode']=='historical_replay' and x['as_of']==end['price']['as_of'] for x in end.values()))

    def test_pause_step_seek_pin_are_immutable(self):
        running=self.clock.pause(False)
        self.assertTrue(self.clock.paused)
        self.assertFalse(running.paused)
        pinned=running.pin().step().pin().pin()
        self.assertEqual(len(pinned.pins),2)
        self.assertEqual(self.clock.pins,())
        self.assertEqual(pinned.step(-1).cursor,self.clock.cursor)
        self.assertEqual(self.clock.step(-1),self.clock)
        last=pinned.seek(at(59))
        self.assertEqual(last.step(),last)
        with self.assertRaises(ValueError):self.clock.seek(at(14))
        with self.assertRaises(ValueError):self.clock.step(2)
        with self.assertRaises(FrozenInstanceError):self.clock.cursor=at(18)

    def test_checkpoint_captures_inputs_and_exact_payload(self):
        clock=self.clock.step().pin()
        inputs={'selection':['NSE:TEST'],'assumptions':{'iv':20}}
        layout={'panels':['price','facts']}
        tools={'price':'v1','facts':'v2'}
        body,digest=clock.checkpoint(inputs=inputs,layout=layout,tool_revisions=tools)
        self.assertEqual((body,digest),clock.checkpoint(inputs=inputs,layout=layout,tool_revisions=tools))
        inputs['assumptions']['iv']=99
        layout['panels'].clear();tools['price']='v9'
        restored,metadata=reopen_checkpoint(body,digest)
        self.assertEqual(restored,clock)
        self.assertEqual(restored.frame(),clock.frame())
        self.assertEqual(metadata['inputs']['assumptions']['iv'],20)
        self.assertEqual(metadata['layout']['panels'],['price','facts'])
        self.assertEqual(metadata['tool_revisions']['price'],'v1')
        with self.assertRaises(ValueError):reopen_checkpoint(body+b' ',digest)
        modified=json.loads(body);modified['panels'][0][1][0]['payload']='00'
        corrupt=json.dumps(modified).encode()
        with self.assertRaises(ValueError):reopen_checkpoint(corrupt,hashlib.sha256(corrupt).hexdigest())

    def test_verified_requires_chronology_and_evidence(self):
        with self.assertRaises(ValueError):observation(15,acquired=None,effective=15)
        with self.assertRaises(ValueError):Observation(at(15),at(15),at(15),b'x','0'*64,'c','v',True)
        with self.assertRaises(ValueError):ReplayClock((('price',(self.late,self.early)),),at(15))
        with self.assertRaises(ValueError):ReplayClock((('price',(self.early,)),('price',(self.early,))),at(15))


class DeskReplayCheckpointTests(unittest.TestCase):
    def test_normal_replay_export_binds_selected_source_and_exact_prefix(self):
        import shutil,subprocess
        from pathlib import Path
        node=shutil.which("node")
        if not node:self.skipTest("Node unavailable")
        source=Path(__file__).parent/"gb_backend"/"web"/"desk"/"lab_tools.py"
        script=r"""
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),crypto=require('node:crypto');
const raw=fs.readFileSync(process.argv[1],'utf8');
const start=raw.indexOf('function dockEvidenceFill('),end=raw.indexOf('function dockDataset(',start);
assert.ok(start>=0&&end>start);
const disconnect=x=>{x.isConnected=false;for(const c of x.children||[])disconnect(c);};
const node=(tag,text)=>({tag,textContent:text,children:[],isConnected:true,disabled:false,
 append(...args){this.children.push(...args);},replaceChildren(...args){for(const c of this.children)disconnect(c);this.children=args;},
 setAttribute(){},value:''});
const find=(el,fn)=>{if(fn(el))return el;for(const x of el.children||[]){const result=find(x,fn);if(result)return result;}return null;};
const downloads=[];
const ctx=vm.createContext({node,epoch:1,TextEncoder,crypto:crypto.webcrypto,dockRenderers:[],
 dockChoice:(label,options,value)=>{const l=node('label',label),p=Object.assign(node('select',''),{value});l.append(p);return [l,p];},
 dockField:(label,type,value)=>{const l=node('label',label),p=Object.assign(node('input',''),{value});l.append(p);return [l,p];},
 dockButton:(text,onclick)=>Object.assign(node('button',text),{onclick}),
 labTable:()=>{},setInterval,clearInterval,
 dockDownload:(name,data)=>downloads.push({name,body:JSON.parse(data)})});
vm.runInContext(raw.slice(start,end),ctx);
const timeline=[{day:'2025-01-01',close:'100.00',volume:null,fetched_at:'2025-01-02T12:00:00Z'},
 {day:'2025-01-03',close:'101.00',volume:'0',fetched_at:'2025-01-04T12:00:00Z'},
 {day:'2025-01-07',close:'999.00',volume:'99',fetched_at:'2025-01-08T12:00:00Z'}];
const report={timeline,limitations:[]};
const digest='a'.repeat(64);
const first={exchange:'NSE',symbol:'ABC',source:'yahoo',status:'stored_history',evidence_sha256:digest,report};
const second={exchange:'BSE',symbol:'XYZ',source:'recorded_fixture',status:'stored_history',evidence_sha256:digest,report};
const host=node('div','');
ctx.dockEvidenceFill(host,'replay',[first,second],{},{});
const button=text=>find(host,n=>n.tag==='button'&&n.textContent===text);
const selected=find(host,n=>n.tag==='select');
const canonical=x=>Array.isArray(x)?'['+x.map(canonical).join(',')+']':x!==null&&typeof x==='object'?'{' + Object.keys(x).sort().map(k=>JSON.stringify(k)+':'+canonical(x[k])).join(',')+'}':JSON.stringify(x);
const verify=(checkpoint,item,index)=>{
 assert.equal(checkpoint.version,1);assert.equal(checkpoint.format,'greenbull-research-replay-v1');
 assert.equal(checkpoint.mode,'historical_observation_replay');
 assert.deepEqual(checkpoint.instrument,{exchange:item.exchange,symbol:item.symbol});
 assert.equal(checkpoint.source,item.source);assert.equal(checkpoint.timeframe,'daily');
 assert.equal(checkpoint.source_evidence_sha256,digest);
 assert.equal(checkpoint.observation_index,index);assert.equal(checkpoint.as_of,timeline[index].day);
 assert.deepEqual(checkpoint.rows,timeline.slice(0,index+1));
 assert.equal(checkpoint.point_in_time_verified,false);assert.equal(checkpoint.live,false);
 assert.equal(checkpoint.execution_eligible,false);
 const {checkpoint_sha256,...payload}=checkpoint;
 assert.match(checkpoint_sha256,/^[a-f0-9]{64}$/);
 assert.equal(checkpoint_sha256,crypto.createHash('sha256').update(canonical(payload),'utf8').digest('hex'));
};
(async()=>{
 await button('Next observation').onclick();
 await button('Export replay checkpoint').onclick();assert.equal(downloads.length,1);
 verify(downloads[0].body,first,1);
 assert.ok(!JSON.stringify(downloads[0].body).includes('999.00'));
 await button('Export replay checkpoint').onclick();assert.equal(downloads.length,2);
 assert.deepEqual(downloads[0].body,downloads[1].body);
 selected.value='1';selected.onchange();
 await button('Next observation').onclick();
 await button('Export replay checkpoint').onclick();assert.equal(downloads.length,3);
 verify(downloads[2].body,second,1);
 assert.deepEqual(downloads[0].body.rows,downloads[2].body.rows);
 assert.notEqual(downloads[0].body.checkpoint_sha256,downloads[2].body.checkpoint_sha256);
 // A hash calculation from an abandoned instrument must not deliver later.
 let resume;
 ctx.crypto={subtle:{digest:(...args)=>new Promise(resolve=>{resume=()=>crypto.webcrypto.subtle.digest(...args).then(resolve);})}};
 const pending=button('Export replay checkpoint').onclick();
 selected.value='0';selected.onchange();resume();await pending;
 assert.equal(downloads.length,3);
 ctx.crypto={};await button('Export replay checkpoint').onclick();
 assert.equal(downloads.length,3);
})().catch(err=>{console.error(err);process.exitCode=1;});
"""
        result=subprocess.run([node,"-e",script,str(source)],capture_output=True,text=True,check=False)
        self.assertEqual(result.returncode,0,result.stderr)


if __name__=='__main__':unittest.main()
