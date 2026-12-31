"""GB-03-22 typed saved branches use the existing isolated scenario mathematics."""
from copy import deepcopy
import json
import subprocess
import unittest
from uuid import uuid4

from gb_backend.ai.research_artifacts import board, branches
from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.lab_layout import validate
from gb_backend.web.desk.lab_artifacts import JS


def template(**extra):
    return dict(spot_shift_pct=0, iv_shift_pp=0, elapsed_days=0, rate_shift_pp=0,
                cost=0, **extra)


def branch(name, **extra):
    return dict(name=name, assumptions=template(**extra), shocks={})


class ScenarioBoardTests(unittest.TestCase):
    def setUp(self):
        self.member=dict(exchange='NSE',symbol='ABC',weight='1')
        self.other=dict(exchange='NSE',symbol='XYZ',weight='3')
        self.draft=dict(underlying='NIFTY',spot=100,valuation_day='2026-12-01',
                        rate_pct=6,legs=[dict(expiry='2026-12-31',option_type='CE',
                                          strike=100,quantity=10,side='BUY',entry=4,
                                          iv_pct=20,exchange_token='123')])

    def test_equity_saved_branch_round_trip_and_receipt(self):
        rows=[branch('Earnings',equity_inputs=dict(eps=5,pe=20,volume=1000,
                    earnings_shift_pct=20,multiple_shift_pct=25,volume_shift_pct=100)),
              branch('Neutral',equity_inputs=dict(eps=5,pe=20))]
        lab_id,panel_id=str(uuid4()),str(uuid4())
        layout=dict(active=lab_id,labs=[dict(id=lab_id,name='Stock Lab',kind='stock',
                    members=[self.member],strategy=None,panels=[dict(id=panel_id,
                    tool='scenario',wide=False,note='',branches=rows)])])
        saved=validate(layout)['labs'][0]['panels'][0]['branches']
        reopened=json.loads(json.dumps(saved))
        result=board('stock',[self.member],None,reopened)
        first,second=result['branches']
        self.assertEqual(first['result']['valuation']['baseline_model_price'],100)
        self.assertEqual(first['result']['valuation']['scenario_model_price'],150)
        self.assertEqual(first['result']['valuation']['scenario_volume'],2000)
        self.assertEqual(first['result']['after_return_pct'],50)
        self.assertEqual(second['result']['after_return_pct'],0)
        self.assertFalse(result['live']);self.assertFalse(result['execution_eligible'])
        for receipt in result['branches']:
            self.assertEqual(canonical({k:v for k,v in receipt.items() if k!='evidence_sha256'})[1],
                             receipt['evidence_sha256'])
        self.assertEqual(result,board('stock',[self.member],None,reopened))

    def test_portfolio_independent_cash_weights_and_fail_closed(self):
        members=[self.member,self.other];old=deepcopy(members)
        row=branch('Allocation',portfolio_inputs=dict(
            member_shocks={'NSE:ABC':10,'NSE:XYZ':-5},
            member_weights={'NSE:ABC':50,'NSE:XYZ':30},cash_weight_pct=20,cash_shock_pct=1))
        result=board('portfolio',members,None,[row])['branches'][0]['result']
        self.assertAlmostEqual(result['after_return_pct'],3.7)
        self.assertEqual(result['correlation_state'],'unavailable_without_synchronized_return_or_covariance_inputs')
        self.assertEqual(members,old)
        invalid=branch('Wrong member',portfolio_inputs=dict(member_weights={'NSE:FOREIGN':10}))
        with self.assertRaises(ValueError):board('portfolio',members,None,[invalid])
        invalid=deepcopy(row);invalid['shocks']={'NSE:ABC':10}
        with self.assertRaises(ValueError):branches([invalid])
        with self.assertRaises(ValueError):board('stock',[self.member],None,[row])

    def test_option_override_and_original_draft_remain_independent(self):
        old=deepcopy(self.draft)
        rows=[branch('Changed',option_overrides=[dict(leg=1,strike=105,quantity=20,entry=2)]),
              branch('Original')]
        result=board('options',[],self.draft,rows)
        first,second=result['branches']
        leg=first['result']['scenario']['legs'][0]
        self.assertEqual((leg['strike'],leg['quantity'],leg['entry'],leg['exchange_token']),(105,20,2,None))
        self.assertEqual(second['result']['scenario']['legs'][0]['strike'],100)
        self.assertEqual(self.draft,old)
        for overrides in ([dict(leg=1,strike=105)], [dict(leg=2,quantity=3)],
                          [dict(leg=1,quantity=True)], [dict(leg=1,quantity=3),dict(leg=1,entry=2)]):
            with self.assertRaises(ValueError):
                board('options',[],self.draft,[branch('Invalid',option_overrides=overrides)])
        with self.assertRaises(ValueError):branches([branch('Invalid',equity_inputs={'code':'exec'})])

    def test_ui_submits_actual_typed_branch_and_renders_evidence(self):
        row=branch('Earnings',equity_inputs=dict(eps=5,pe=20,earnings_shift_pct=20))
        response=board('stock',[self.member],None,[row])
        # The mounted handler is real JS; API response is generated by actual server math.
        script=r"""
const assert=require('node:assert/strict');
class E{constructor(text=''){this.textContent=text;this.value='';this.children=[];this.isConnected=true;}
 append(...children){this.children.push(...children);} replaceChildren(...children){this.children=children;} checkValidity(){return true;}}
const node=(tag,text)=>new E(text), fields={},tables=[],calls=[],downloads=[];
const dockField=(title,type,value,attrs)=>{const label=new E(title),input=new E();input.value=value;fields[title]=input;label.append(input);return [label,input];};
const dockButton=(name,onclick)=>{const e=new E(name);e.onclick=onclick;return e;};
const dockTouch=()=>{},labTable=(host,head,rows)=>tables.push({head,rows}),dockDownload=(name,body)=>downloads.push(JSON.parse(body));
let epoch=1;const response=JSON.parse(process.argv[1]);let returned=response;const api=async(path,body)=>{calls.push(body);return returned;};
const all=(e)=>[e,...e.children.flatMap(all)];
const btn=(h,name)=>all(h).find(e=>e.textContent===name&&e.onclick);
"""
        checks=r"""
(async()=>{
 const host=new E(),panel={branches:[]};
 const controls=Object.fromEntries(['spot_shift_pct','iv_shift_pp','elapsed_days','rate_shift_pp','cost'].map(k=>[k,Object.assign(new E(),{value:'0'})]));
 dockBranchBoard(host,{kind:'stock',members:[{exchange:'NSE',symbol:'ABC',weight:'1'}]},panel,controls);
 fields['Scenario branch name'].value='Earnings';fields['Baseline EPS'].value='5';fields['Baseline PE'].value='20';
 fields['Earnings shock (%)'].value='20';
 btn(host,'Add scenario branch').onclick();
 assert.equal(panel.branches[0].assumptions.equity_inputs.eps,5);
 await btn(host,'Compare saved branches').onclick();
 assert.deepEqual(calls[0].branches,panel.branches);
 assert(tables.some(x=>x.head[0]==='Model field'&&x.rows.some(y=>y[0]==='scenario_model_price'&&y[1]===120)));
 btn(host,'Export comparison receipts').onclick();assert.deepEqual(downloads[0],response);
 returned=structuredClone(response);returned.branches[0].branch.assumptions.equity_inputs.eps=6;
 await btn(host,'Compare saved branches').onclick();
 assert(!btn(host,'Export comparison receipts'));assert(all(host).some(e=>e.textContent==='Scenario evidence scope mismatch'));
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        subprocess.run(['node','-e',script+JS+checks,json.dumps(response)],check=True,timeout=15)
