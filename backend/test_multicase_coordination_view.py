"""Actual renderer: durable group evidence only; malformed claims fail closed."""
import json,shutil,subprocess,unittest
import test_multicase_coordination_review as coordination_fixtures
from gb_backend.execution.multicase_coordination_review import coordination_review
from gb_backend.web.desk.multicase_coordination_view import JS

class CoordinationView(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"),"Node required")
    def test_scope_amounts_and_malformed_claims(self):
        fixture=coordination_fixtures.Coordination();fixture.setUp();fixture.pending()
        proof=coordination_review(fixture.state,fixture.now)
        groups=[dict(index=g["case_index"],missing=len(g["missing_leg_ids"]),legs=g["legs"])
                for g in fixture.state["confirmed_case_groups"]]
        script="const proof="+json.dumps(proof)+";const groups="+json.dumps(groups)+";\n"+r"""
const assert=require('node:assert/strict');
function node(tag,text=''){return {tag,textContent:text,children:[],append(...x){this.children.push(...x);}};}
const all=n=>n.textContent+' '+n.children.map(all).join(' ');
"""+JS+r"""
const host=node('div');appendMulticaseCoordination(host,proof,'a'.repeat(64),groups);
assert.match(all(host),/Long 10.*Short 10.*basis ₹2000/);
assert.match(all(host),/Global holds: pending reconciliation.*account risk unavailable/);
assert.match(all(host),/not marked exposure, complete account position/);
const variants=[];
for(const patch of [{execution_eligible:true},{complete_account_position:true},{confirmed_remaining_premium_basis:'9999'},
 {confirmed_long_open_units:20},{global_holds:[]},{group_state:'observed_groups_flat'},
 {strategy_revision:'b'.repeat(64)},{candidates:[{side:'sell'}]}])variants.push({...proof,...patch});
variants.push({...proof,groups:[{...proof.groups[0],confirmed_long_open_units:9},proof.groups[1]]});
for(const bad of variants){const h=node('div');assert.throws(()=>appendMulticaseCoordination(h,bad,'a'.repeat(64),groups));assert.equal(h.children.length,0);}
const mismatch=structuredClone(groups);mismatch[0].legs[0].remaining_cost='9';
const h=node('div');assert.throws(()=>appendMulticaseCoordination(h,proof,'a'.repeat(64),mismatch));assert.equal(h.children.length,0);
appendMulticaseCoordination(h,{state:'unavailable',confirmed_remaining_premium_basis:'9999'},'a'.repeat(64));
assert.doesNotMatch(all(h),/9999/);assert.match(all(h),/unavailable/);
"""
        r=subprocess.run(["node"],input=script,text=True,capture_output=True,timeout=15)
        self.assertEqual(r.returncode,0,r.stderr)
