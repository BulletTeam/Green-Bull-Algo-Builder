'use strict';
// Actual trade replay canvas renderer in a recording 2D-context fixture. No
// market requests: all candles, level values and marks below are synthetic.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(process.argv[2]||path.join(__dirname,'../builder/ui/js/34_tradechart.js'),'utf8');
function render(W,H,R,o){
  const labels=[],strokes=[],rects=[];
  const g={font:'10px sans-serif',textAlign:'left',fillStyle:'',strokeStyle:'',textBaseline:'middle',
    measureText:t=>({width:String(t).length*6}),setTransform(){},clearRect(){},setLineDash(){},
    beginPath(){this.points=[];},moveTo(x,y){this.points.push([x,y]);},lineTo(x,y){this.points.push([x,y]);},
    closePath(){},fill(){},arc(){},fillRect(){},roundRect(x,y,w,h){rects.push({x,y,w,h,color:this.fillStyle});},
    stroke(){strokes.push({color:this.strokeStyle,points:this.points.slice()});},
    fillText(t,x,y){labels.push({text:String(t),x,y,color:this.fillStyle,align:this.textAlign,width:this.measureText(t).width});}};
  const cv={_w:W,_h:H,_dpr:1,_id:'prem',getContext:()=>g};
  const ctx=vm.createContext({cv,o,R});vm.runInContext(source,ctx);vm.runInContext('drawPane(cv,o,R)',ctx);
  return {labels,strokes,rects,cv};
}
const bar=(t,p)=>({t,o:p,h:p+1,l:p-1,c:p});
const levels=[{name:'Entry',v:100.25,color:'#4f9cff'},{name:'Target',v:104.25,color:'#2ecc71'},{name:'T1',v:104.25,color:'#f5c542'}];
const marks=[{k:'in',t:60,p:100.25},{k:'out',t:180,p:104.25,win:true},{k:'part',t:180,p:104.25,why:'T1',q:1},
  {k:'mark',t:900,p:105}];
const o={id:'prem',title:'Premium 1m',last:true,step:60,lstep:60,bars:[bar(60,100.25),bar(180,104.25)],hlines:levels,marks,lines:[]};
const R={a:0,b:300,cx:null,cy:null};
const result=render(320,250,R,o);
const label=(name)=>result.labels.find(x=>x.text===name||x.text.startsWith(name+' '));
const target=label('Target'),t1=label('T1');
assert.ok(target&&t1,'both same-price target level labels are rendered');
assert.notEqual(target.y,t1.y,'same-price target lines must have separately readable labels, not overlap');
const levelStroke=(color)=>result.strokes.find(s=>s.color===color&&s.points.length===2&&s.points[0][0]===2&&s.points[1][0]===268);
assert.ok(levelStroke('#2ecc71')&&levelStroke('#f5c542'));
assert.equal(levelStroke('#2ecc71').points[0][1],levelStroke('#f5c542').points[0][1],'actual same-price levels remain anchored to exactly the same y coordinate');
assert.ok(label('Exit')&&label('Entry'),'recorded entry and exit labels remain explicit');
assert.ok(result.labels.some(x=>x.text==='Exit 104.25'),'marker price retains decimal precision');
assert.ok(result.labels.some(x=>x.text==='T1 ×1 104.25'),'partial exit quantity and price retained');
assert.ok(!result.labels.some(x=>x.text.startsWith('MTM ')),'offscreen marker never pins fake label at visible edge');
const badgeColors=new Set(['#4f9cff','#2ecc71','#f5c542','#26c281','#ff5d5d','#c3b6ff']);
const badges=result.rects.filter(r=>badgeColors.has(r.color));
assert.ok(badges.length>=5);
for(let i=0;i<badges.length;i++){
 const a=badges[i];assert.ok(a.x>=2&&a.x+a.w<=268&&a.y>=24&&a.y+a.h<=230,'label within plot bounds');
 for(let j=i+1;j<badges.length;j++){const b=badges[j];assert.ok(a.x+a.w<=b.x||b.x+b.w<=a.x||a.y+a.h<=b.y||b.y+b.h<=a.y,'trade labels do not overlap');}
}
const zoom=render(320,250,{...R,a:150,b:240},o);
assert.ok(zoom.labels.some(x=>x.text==='Exit 104.25'));
assert.ok(!zoom.labels.some(x=>x.text==='Entry 100.25'),'offscreen entry event is not shown as a visible marker');
const exactLink=result.strokes.find(s=>s.color==='#26c281'&&s.points.length===2&&Math.abs(s.points[0][0]-(2+90/300*266))<1e-8&&Math.abs(s.points[1][0]-(2+210/300*266))<1e-8);
assert.ok(exactLink);assert.ok(Math.abs(result.cv._inv(exactLink.points[0][1])-100.25)<1e-8);
assert.ok(Math.abs(result.cv._inv(exactLink.points[1][1])-104.25)<1e-8,'entry-to-exit connector remains at exact recorded prices');
const coarse=render(320,250,R,{...o,step:300,markStep:60});
const coarseLink=coarse.strokes.find(s=>s.color==='#26c281'&&s.points.length===2&&Math.abs(s.points[0][0]-(2+90/300*266))<1e-8&&Math.abs(s.points[1][0]-(2+210/300*266))<1e-8);
assert.ok(coarseLink,'coarser candle display never moves exact recorded marker X coordinates');
const mtm=render(320,250,R,{...o,marks:[{k:'mark',t:180,p:104.25}]});
assert.ok(mtm.labels.some(x=>x.text==='MTM 104.25'));assert.ok(!mtm.labels.some(x=>x.text==='Exit 104.25'),'mark is not a recorded exit');
const crowded=render(220,250,R,{...o,marks:[...marks,...Array.from({length:25},(_,i)=>({k:'part',t:180,p:104.25,why:'T1',q:i+1}))]});
assert.ok(crowded.labels.some(x=>/^\+\d+ labels · Zoom in$/.test(x.text)),'crowded viewport reports compressed labels rather than overlapping');
const dense=crowded.rects.filter(r=>badgeColors.has(r.color));
for(let i=0;i<dense.length;i++)for(let j=i+1;j<dense.length;j++){
  const a=dense[i],b=dense[j];assert.ok(a.x+a.w<=b.x||b.x+b.w<=a.x||a.y+a.h<=b.y||b.y+b.h<=a.y,'dense mobile labels remain separate');
}
console.log('Trade replay coincident target/exit labels, exact anchors, price precision, bounded badges and offscreen marker filtering PASS');
