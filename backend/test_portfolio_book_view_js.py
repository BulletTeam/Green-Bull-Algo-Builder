"""Exact quantity editing and missing numeric chart values."""
import shutil
import subprocess
from unittest import TestCase,skipUnless
from gb_backend.web.desk.portfolio_book_view import JS


@skipUnless(shutil.which("node"),"Node unavailable")
class PortfolioBookViewTests(TestCase):
    def run_js(self,body):
        result=subprocess.run(["node","-"],input=JS+"\n"+body,text=True,
                              capture_output=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_decimal_bounds_do_not_round_large_quantities(self):
        self.run_js("""
const assert=require('node:assert/strict');
const input={value:'99999999999999.999999',min:'0.000001',max:'99999999999999.999999',
 step:'0.000001',getAttribute:()=> 'Quantity',checkValidity:()=>false};
assert.equal(bookDecimal(input),'99999999999999.999999');
for(const value of ['100000000000000','0.0000001','1e2','0','-1','NaN'])
 assert.throws(()=>bookDecimal({...input,value}));
assert.equal(bookDecimal({...input,value:''},true),null);
assert.throws(()=>bookDecimal({...input,value:''}));
assert.equal(bookDecimal({...input,value:'-100.00',min:'-100',max:'200',step:'0.01'}),'-100.00');
""")

    def test_missing_index_values_are_not_zero(self):
        self.run_js("""
const assert=require('node:assert/strict');
for(const value of [null,undefined,'',false,[],{},'NaN','0x2',' 10 '])
 assert.equal(bookPlotNumber(value),null);
assert.equal(bookPlotNumber('0.0000'),0);
assert.equal(bookPlotNumber('-12.5000'),-12.5);
assert.equal(bookPlotNumber(100),100);
""")
