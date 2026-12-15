"""Indicator catalogue and rule-selection behavior share one configuration map."""
from pathlib import Path
import json
import shutil
import subprocess
import unittest

import algo_builder as builder


@unittest.skipUnless(shutil.which("node"), "Node is required for Builder JS contract")
class StrategyIndicatorSettingsTests(unittest.TestCase):
    def test_only_configured_indicators_and_engine_parameters_are_visible(self):
        source=Path(__file__).resolve().parents[1]/"ui/js/10_build.js"
        fixture=r"""
const fs=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const code=fs.readFileSync(process.argv[1],'utf8');
const defaults=JSON.parse(process.argv[2]);
const start=code.indexOf('const GB_INDICATOR_SETTINGS');
const end=code.indexOf('let gbRefreshIndicatorSettings',start);
assert(start>=0&&end>start);
const c=vm.createContext({});
vm.runInContext(code.slice(start,end)+';globalThis.catalog=GB_INDICATOR_SETTINGS;globalThis.pick=gbStrategyIndicatorSelection;globalThis.allowed=gbAllowedRuleSources;',c);
const keys=x=>Array.from(x).sort();
const params=c.catalog.filter(([, , ,fields])=>fields.length);
assert.deepEqual(keys(params.map(([id])=>id)),keys(Object.keys(defaults.ind)));
for(const [id,,,fields] of params)assert.deepEqual(keys(fields.map(([k])=>k)),keys(Object.keys(defaults.ind[id])));
const rule=(l,op,r,on=true)=>({on,l,op,r});
const draft={general:{indicator_selection:['macd','macd','unknown']},
 cases:[{entry:[rule('dip','above','dim'),rule('close','above','bbup'),rule('st2dir','rising','ma3')],
 exit:[rule('bodyatr','below','bblow'),rule('rvol','above','volsma'),rule('vwap','above','orbh'),
 rule('nr7','above','number',false)]}]};
const output=c.pick(draft);
assert.deepEqual(keys(output.used),['adx','atr','bb','orb','st2','vol','vwap']);
assert.deepEqual(keys(output.selected),['adx','atr','bb','macd','orb','st2','vol','vwap']);
assert.deepEqual(keys(c.pick({general:{},cases:[]}).selected),[]);
assert.deepEqual(keys(c.pick(defaults).selected),['orb','rsi','vwap']);
const ordinary=c.allowed(defaults,'close',true);
assert(ordinary.has('close')&&ordinary.has('orbm')&&ordinary.has('rsi')&&!ordinary.has('macd_l')&&!ordinary.has('number'));
const selected=c.allowed(draft,'close',false);
assert(selected.has('macd_l')&&selected.has('macd_s')&&selected.has('macd_h')&&selected.has('number'));
assert(!selected.has('ma3')&&!selected.has('nr7'));
const legacy=c.allowed(defaults,'macd_h',true);
assert(legacy.has('macd_h')&&!legacy.has('macd_l'));

"""
        r=subprocess.run(["node","-e",fixture,str(source),json.dumps(builder.default_settings())],
                         capture_output=True,text=True,timeout=15)
        self.assertEqual(r.returncode,0,r.stderr)
