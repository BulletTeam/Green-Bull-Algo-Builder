"""Global Desk header search keeps ambiguous instruments explicitly selected."""
from pathlib import Path
import shutil
import subprocess
import unittest


class HeaderSearchUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for header keyboard workflow")
    def test_enter_never_guesses_exchange_or_prefix(self):
        text = (Path(__file__).parent / "gb_backend/web/desk/quant_lab_shell.py").read_text()
        src = text[text.index("const quantSearch=(()=>{"):text.index("function quantInstrumentLink(")]
        fixture = r"""
const assert=require('node:assert/strict');
function el(attrs={}){
 return {id:attrs.id,children:[],attrs:{...attrs},hidden:false,isConnected:true,value:'',handlers:{},
  setAttribute(k,v){this.attrs[k]=v;},removeAttribute(k){delete this.attrs[k];},append(...xs){this.children.push(...xs);},
  replaceChildren(){for(const c of this.children)c.isConnected=false;this.children=[];},closest(){return null;},
  addEventListener(type,fn){this.handlers[type]=fn;},querySelector(){return icon;},contains(){return false;},
  scrollIntoView(){},blur(){document.activeElement=null;}};
}
const icon=el(),input=el(),slot=el(),box=el();
const document={hidden:false,activeElement:input,addEventListener(){},querySelector(){return null;}};
let gbQuantPage='home';
const $=selector=>({'#gs':input,'.gsearch':slot,'#gsr':box})[selector]??null;
const h=(tag,attrs,...children)=>{const e=el(attrs);e.append(...children.filter(Boolean));return e;};
const ic=()=>'',GB_HOME_INDEX_NAMES={N50:'NIFTY 50',BN:'BANK NIFTY',SEN:'SENSEX',FIN:'FIN NIFTY'};
const quantValidInstrument=item=>!!item&&typeof item.symbol==='string'&&['NSE','BSE'].includes(item.exchange);
const opened=[],requests=[];
let results={NSE:[{symbol:'TCS',name:'Tata Consultancy',exchange:'NSE'}],BSE:[{symbol:'TCS',name:'Tata Consultancy',exchange:'BSE'}]};
const quantSession={account:()=> 'owner',async request(path,payload){requests.push([path,payload]);if(results[payload.exchange]===null)throw Error('unavailable');return {items:results[payload.exchange]};}};
const openQuantInstrument=item=>opened.push(item);
const timeout=setTimeout;global.setTimeout=(fn,ms)=>timeout(fn,0);
const settle=()=>new Promise(resolve=>timeout(resolve,10));
const key=k=>input.handlers.keydown({key:k,preventDefault(){}});
async function search(term){input.value=term;document.activeElement=input;input.handlers.input();await settle();}
"""
        test = r"""
(async()=>{
 quantSearch.enable(true);await search('TCS');
 key('Enter');assert.equal(opened.length,0);assert.equal(input.attrs['aria-expanded'],'true');
 assert.match(box.children[0].textContent,/exchange|choose/i);
 key('ArrowDown');key('Enter');assert.equal(opened.length,1);assert.equal(opened[0].exchange,'BSE');
 // One exact result across both responsive catalogs may open directly.
 results.BSE=[];await search('TCS');key('Enter');assert.equal(opened.length,2);assert.equal(opened[1].exchange,'NSE');
 // A prefix is not an exact instrument selection even when only one visible result.
 await search('TC');key('Enter');assert.equal(opened.length,2);
 key('ArrowDown');key('Enter');assert.equal(opened.length,3);
 // An unavailable second catalog means even an exact symbol is potentially ambiguous.
 results.BSE=null;await search('TCS');key('Enter');assert.equal(opened.length,3);
 key('ArrowDown');key('Enter');assert.equal(opened.length,4);
 // A server-capped response does not prove there is no hidden exact name match.
 results.NSE=Array.from({length:30},(_,i)=>({symbol:i===0?'TCS':'TCS'+i,name:'Other',exchange:'NSE'}));
 results.BSE=[];await search('TCS');key('Enter');assert.equal(opened.length,4);
 // Exact known index label can be used when both catalogs have responded.
 results.NSE=[];results.BSE=[];await search('BANK NIFTY');key('Enter');
 assert.equal(opened.length,5);assert.equal(opened[4].symbol,'BN');assert.equal(opened[4].exchange,'INDEX');
 // Escape closes suggestions and Enter after dismissal cannot use stale rows.
 await search('NIFTY');key('Escape');key('Enter');assert.equal(opened.length,5);
 // An exact company name with a different ticker must not disappear below
 // the eight visible slots simply because partial ticker prefixes sort first.
 const partials=Array.from({length:8},(_,i)=>({symbol:'ACME'+i,name:'Acme subsidiary '+i,exchange:'NSE'}));
 results.NSE=[...partials,{symbol:'ZZZ',name:'ACME',exchange:'NSE'}];results.BSE=[];
 await search('ACME');key('Enter');
 assert.equal(opened.length,6,'exact company label must remain reachable before prefix matches');assert.equal(opened[5].symbol,'ZZZ');
 // A duplicate exact company name stays ambiguous but both exact options
 // precede partial ticker matches so the user can choose explicitly.
 results.BSE=[{symbol:'YYY',name:'ACME',exchange:'BSE'}];await search('ACME');key('Enter');
 assert.equal(opened.length,6);key('ArrowDown');key('Enter');
 assert.equal(opened.length,7);assert.equal(opened[6].symbol,'YYY');assert.equal(opened[6].exchange,'BSE');
 // A capped result stays ambiguous even if the exact label is now visible.
 results.NSE=Array.from({length:30},(_,i)=>i===29?{symbol:'ZZZ',name:'ACME',exchange:'NSE'}:{symbol:'ACME'+i,name:'Other',exchange:'NSE'});
 results.BSE=[];await search('ACME');key('Enter');assert.equal(opened.length,7);
 key('ArrowDown');key('Enter');assert.equal(opened[7].symbol,'ZZZ');
 assert.ok(requests.every(([path])=>path==='/api/workspace/labs/catalog'));

})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        result = subprocess.run(["node"], input=fixture+"\n"+src+"\n"+test,
                                text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
