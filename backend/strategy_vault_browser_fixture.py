"""Run the real browser shell with synthetic owner-scoped HTTP receipts; no broker calls."""
import json,uuid,re,datetime as dt,os,tempfile,struct
from gb_backend.web.desk.quant_lab_shell import quant_lab_preview_document
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
html,policy=quant_lab_preview_document()
output=Path(os.environ.get('GB_VAULT_PREVIEW_DIR') or tempfile.mkdtemp(prefix='gb-vault-fixture-')).resolve()
output.mkdir(parents=True, exist_ok=True)
origin='http://localhost:9027'
uid='2b7c5304-4fb0-41c8-9eb1-ba204a07a102'
def mk(n,name,instrument,public):
 return dict(strategy_id=str(uuid.UUID(int=n)),snapshot_hash=hex(n)[2:]*64,code=str(100000000000000000000000+n),name=name,instrument=instrument,is_public=public,visibility_revision=1,source_id=str(uuid.UUID(int=n)))
rows=[mk(1,'BB CE 500','BN',False),mk(2,'BB Breakout + RSI','N50',True),mk(3,'Opening Range','FIN',False)]
folderset=['Bank Nifty setup','Index research'];trash=[]
def folder_id(name):return str(uuid.uuid5(uuid.NAMESPACE_URL,'fixture-folder:'+name))
rows[0].update(folder='Bank Nifty setup',pinned=True,note='Opening range · 5-minute signals',
 last_backtest=dict(first='2026-01-05',last='2026-02-06',trades=25,net_pnl='3090',
                    max_drawdown='260',win_rate='64',recorded_at='2026-02-07T09:00:00+00:00'))
rows[1].update(folder='Index research',
 last_backtest=dict(first='2026-01-05',last='2026-02-06',trades=25,net_pnl='-2090',
                    max_drawdown='720',win_rate='48',recorded_at='2026-02-07T09:00:00+00:00'))
seen=[];errors=[]
settings=dict(general=dict(tf=5,fresh=False,win_from='09:20',win_to='09:30'),ind={},cases=[dict(name='Fixture case',entry=[dict(l='volume',op='above',r='number',num=1)])])
def receive(route):
 k=urlsplit(route.request.url).path;m=route.request.method
 if k=='/quant-lab':
  return route.fulfill(status=200,content_type='text/html',headers={'content-security-policy':policy},body=html)
 data=route.request.post_data_json if m=='POST' else None
 seen.append((k,m,data,route.request.header_value('x-gb-principal')))
 if k=='/api/workspace/quant-lab/startup':
  return route.fulfill(json=dict(product='Green Bull The Quant Analysis Lab',execution_eligible=False,session=dict(uid=uid,username='preview',role='trader'),home=dict(watchlist=dict(state='available',items=[]),market_session='unverified'),spot=[dict(instrument=i,source='upstox_spot',live=False,coverage_verified=False,state='unavailable',last_observation=None) for i in ['N50','BN','SEN','FIN']]))
 if k=='/api/auth/me':
  return route.fulfill(json=dict(uid=uid,username='preview',role='trader'))
 if k=='/api/auth/logout':
  return route.fulfill(json={'ok':True})
 if k in ('/api/workspace/strategies','/api/workspace/strategies/organization'):
  return route.fulfill(json={'items':rows[:],'truncated':False,'folders':[{'name':x,'folder_id':folder_id(x)} for x in folderset],'archived':trash[:]})
 if k=='/api/workspace/strategies/compare-folders':
  folder=data['folder']
  if folder is None:return route.fulfill(json={'folders':[{'name':x,'folder_id':folder_id(x)} for x in folderset]})
  found=[x for x in rows if (not x.get('folder') if folder=='unfiled' else folder_id(x.get('folder') or '')==folder)]
  start=data['offset']
  return route.fulfill(json={'items':found[start:start+20],'next_offset':start+20 if len(found)>start+20 else None})
 if k=='/api/workspace/strategies/resolve-selection':
  found=[x for x in rows if x['strategy_id'] in data['strategy_ids'] or folder_id(x.get('folder') or '') in data['folder_ids']]
  return route.fulfill(json={'items':found if len(found)<=4 else [],'too_many':len(found)>4,'unsupported':False})
 if k=='/api/workspace/strategies/bulk-trash':
  archived=0;unfiled=0;removed=0
  for ref in data['strategies']:
   item=next(x for x in rows if x['strategy_id']==ref['strategy_id'])
   assert item['visibility_revision']==ref['visibility_revision']
   item.update(visibility_revision=ref['visibility_revision']+1,is_public=False)
   rows.remove(item);trash.append(item);archived+=1
  for name in folderset[:]:
   if folder_id(name) not in data['folder_ids']:continue
   for item in rows+trash:
    if item.get('folder')==name:item['folder']=None;unfiled+=1
   folderset.remove(name);removed+=1
  return route.fulfill(json=dict(archived=archived,folders_removed=removed,unfiled=unfiled))
 if k=='/api/workspace/strategies/compare-search':
  catalog=rows+[{**mk(200+i,'Review universe '+str(i),'N50',False),'snapshot_hash':f'{200+i:064x}'} for i in range(120)]
  q=data['query'].lower()
  found=[x for x in catalog if any(q in str(x[field]).lower() for field in ('name','instrument','code','strategy_id'))]
  return route.fulfill(json={'items':found[:8],'more':len(found)>8})
 if k=='/api/workspace/trading/templates':
  return route.fulfill(json=dict(items=rows[:],warmup_configured=False,live_orders_enabled=False))
 if k=='/api/workspace/trading/runs':
  return route.fulfill(json=dict(items=[],paper_capacity=dict(available=0,active=1,limit=1),live_orders_enabled=False))
 if k=='/api/workspace/backtest/saved':
  item=next(x for x in rows if x['strategy_id']==data['strategy_id'])
  assert sorted(data)==['normal_from','normal_to','snapshot_hash','strategy_id']
  from_day,to_day=data['normal_from'],data['normal_to']
  days=[from_day,to_day]
  pnl=[50,-10] if item['name']=='BB CE 500' else [-20,10]
  if from_day=='2026-01-05':
   first,last=dt.date.fromisoformat(from_day),dt.date.fromisoformat(to_day)
   days=[(first+dt.timedelta(days=n)).isoformat() for n in range((last-first).days+1)
         if (first+dt.timedelta(days=n)).weekday()<5]
   basis=([140,-65,210,90,-130,260,-80,105,140,-100,60] if item['name']=='BB CE 500'
          else [-45,110,60,-40,115,75,-30,90,-95,135,30])
   pnl=[basis[i%len(basis)] for i in range(len(days))]

  return route.fulfill(json=dict(strategy_id=item['strategy_id'],snapshot_hash=item['snapshot_hash'],instrument=item['instrument'],
   normal_dates=dict(first=from_day,last=to_day),archive_source='existing_archive',execution_eligible=False,live_orders_enabled=False,
   backtest_performed=True,dataset=dict(state='stored_history',reviewed_open_dates=days,scope=dict(first=from_day,last=to_day,spot_source='fixture_archive')),
   result=dict(stats={'all':{'n':len(pnl)}},trades=[dict(date=day,net=net) for day,net in zip(days,pnl)])))
 if k=='/api/workspace/backtest/coverage':
  item=next(x for x in rows if x['strategy_id']==data['strategy_id'])
  return route.fulfill(json=dict(strategy_id=item['strategy_id'],snapshot_hash=item['snapshot_hash'],instrument=item['instrument'],archive_source=data['archive_source'],execution_eligible=False,live_orders_enabled=False,state='unavailable',reason='history_unavailable'))
 if k=='/api/workspace/strategies/import':
  assert data['code']==rows[1]['code']
  rows.append(mk(4,'Imported strategy','N50',False));return route.fulfill(status=201,json=rows[-1])
 if k=='/api/workspace/strategies/save':
  rows.append(mk(5,data['name'],data['instrument'],False));return route.fulfill(status=201,json=rows[-1])
 if k.startswith('/api/workspace/strategies/folders/') and m=='POST':
  name=data['name']
  if k.endswith('/create'):
   folderset.append(name)
  elif k.endswith('/rename'):
   folderset[folderset.index(name)]=data['new_name']
   for row in rows+trash:
    if row.get('folder')==name:row['folder']=data['new_name']
  elif k.endswith('/remove'):
   folderset.remove(name)
   for row in rows+trash:
    if row.get('folder')==name:row['folder']=None
  return route.fulfill(json={'ok':True})
 if k.endswith('/strategies/restore') and m=='POST':
  item=next(x for x in trash if x['strategy_id']==data['strategy_id'])
  assert item['visibility_revision']==data['visibility_revision']
  trash.remove(item);item['visibility_revision']+=1;rows.append(item)
  return route.fulfill(json=item)
 if k.startswith('/api/workspace/strategies/') and m=='POST':
  item=next(x for x in rows if x['strategy_id']==data['strategy_id'])
  if k.endswith('/export'):
   return route.fulfill(json={**item,'settings':settings})
  if k.endswith('/review'):
   return route.fulfill(json={**item,'execution_eligible':False,'backtest_performed':False,'timeframe':5,'signal_chart':'Spot','cases':[],'limitations':[]})
  if k.endswith('/visibility'):
   assert data['visibility_revision']==item['visibility_revision']
   item['is_public']=data['is_public'];item['visibility_revision']+=1
   return route.fulfill(json=item)
  if k.endswith('/organize'):
   item.update({k:v for k,v in data.items() if k in {'folder','note','pinned'}})
   return route.fulfill(json=item)
  if k.endswith('/duplicate'):
   copy=mk(6,item['name']+' copy',item['instrument'],False);rows.append(copy)
   return route.fulfill(json=copy)
  if k.endswith('/archive'):
   assert data['visibility_revision']==item['visibility_revision']
   rows.remove(item);item['visibility_revision']+=1;item['is_public']=False;trash.append(item)
   return route.fulfill(json={**item,'archived':True})
 if k=='/api/workspace/trading/start':
  errors.append('No order/simulation submit is permitted in this test')
 return route.fulfill(status=404,json={'error':'Fixture endpoint unavailable'})
def open_vault(p):
 if p.evaluate("matchMedia('(max-width:899px)').matches"):
  if not p.locator('#drawer').is_visible():p.locator('#menubtn').click()
 p.locator('#quantNavLibrary').click()
 expect(p.locator('#t-pre')).to_be_visible()
 expect(p.get_by_role('heading',name='Strategy Library')).to_be_visible()
def match(s,n=0):
 return [x for x in seen[n:] if x[0].endswith(s)]
with sync_playwright() as pw:
 browser=pw.chromium.launch(executable_path=os.environ.get('GB_BROWSER_EXECUTABLE'),args=['--no-sandbox','--disable-dev-shm-usage'])
 ctx=browser.new_context(viewport=dict(width=430,height=950),device_scale_factor=2,is_mobile=True,has_touch=True,permissions=['clipboard-read','clipboard-write'])
 ctx.route('**/*',receive)
 p=ctx.new_page();p.on('pageerror',lambda e: errors.append(getattr(e,'stack',None) or str(e)))
 p.goto(origin+'/quant-lab');open_vault(p)
 accent=lambda: p.locator('.vault-primary').first.evaluate('(el)=>getComputedStyle(el).backgroundColor')
 semantic=lambda: p.locator('.vault-gain').first.evaluate('(el)=>getComputedStyle(el).color')
 terminal=lambda: p.locator('main').evaluate("(el)=>({Art:getComputedStyle(el,'::before').backgroundImage,Intensity:getComputedStyle(el,'::before').opacity,Height:getComputedStyle(el,'::before').height,Main:getComputedStyle(el).height})")
 appearance=lambda: (p.locator('#menubtn').click(),p.locator('#quantNavSettings').click())
 palette=lambda name: p.locator('#quantTheme label[data-palette='+name+']').click()
 expect(p.locator('html')).to_have_attribute('data-theme','amber')
 fonts=p.evaluate("""async()=>{
  const el=['#deskLibrary h3','.vault-card-head h5','.vault-primary','.vault-backtest-stats dt','.vault-backtest-stats dd'];
  const names=el.map(s=>getComputedStyle(document.querySelector(s)).fontFamily.split(',')[0].replaceAll('"',''));
  await Promise.all(names.map(name=>document.fonts.load('600 16px "'+name+'"','Bank Nifty 500')));
  return {names,ready:names.every(name=>document.fonts.check('600 16px "'+name+'"','Bank Nifty 500'))};
 }""")
 assert fonts=={'names':['GB Display','GB Identity','GB Body','GB Label','GB Numeric'],'ready':True},fonts
 amber, gain = accent(),semantic()
 nameColour=lambda: p.locator('.vault-card-head h5').first.evaluate('(el)=>getComputedStyle(el).color')
 nameAmber=nameColour()
 values=p.locator('.vault-backtest-stats').first
 assert values.locator('dt').first.evaluate('(el)=>getComputedStyle(el).fontFamily')!=values.locator('dd').first.evaluate('(el)=>getComputedStyle(el).fontFamily')
 expect(p.locator('.vault-gain').first).to_contain_text('+₹3,090')
 expect(p.locator('.vault-loss').first).to_contain_text('−₹2,090')
 expect(p.locator('#libraryItems .vault-strategy').filter(has=p.get_by_role('heading',name='Opening Range',exact=True))).to_contain_text('No completed Backtest saved yet.')
 assert values.locator('.vault-risk').evaluate('(el)=>getComputedStyle(el).color')=='rgb(255, 207, 101)'
 assert values.locator('dd').nth(2).evaluate('(el)=>getComputedStyle(el).color')=='rgb(240, 244, 251)'
 art=terminal();assert 'svg' in art['Art'] and '32dba0' in art['Art'] and 'ff596e' in art['Art'] and art['Height']==art['Main']
 edge=lambda: p.locator('#libraryItems .vault-strategy').first.evaluate('(el)=>getComputedStyle(el).borderTopColor')
 default_edge=edge()
 glass=p.evaluate("""()=>{
  const c=document.createElement('canvas');c.width=c.height=1;const ctx=c.getContext('2d');
  const alpha=s=>{ctx.clearRect(0,0,1,1);ctx.fillStyle=getComputedStyle(document.querySelector(s)).backgroundColor;
   ctx.fillRect(0,0,1,1);return ctx.getImageData(0,0,1,1).data[3];};
  return {grid:getComputedStyle(document.documentElement).getPropertyValue('--qt-grid').trim(),
   card:alpha('.vault-strategy'),metric:alpha('.vault-backtest-stats>div'),
   textOpacity:getComputedStyle(document.querySelector('.vault-backtest-stats dd')).opacity};
 }""")
 assert glass['grid']=='#8ce2b523' and 227<=glass['card']<=238 and glass['metric']>=244 and glass['textOpacity']=='1',glass

 assert default_edge.startswith('color(srgb') or default_edge.startswith('rgb(')
 brand=lambda: p.evaluate('getComputedStyle(document.body).backgroundImage')
 brand_backdrop=brand()
 assert 'radial-gradient' in brand_backdrop and 'linear-gradient' in brand_backdrop
 assert p.locator('html').evaluate("(el)=>getComputedStyle(el).getPropertyValue('--qt-brand').trim()")=='#43d591'
 appearance()
 expect(p.get_by_role('heading',name='Theme & Language')).to_be_visible()
 palette('emerald')
 expect(p.locator('html')).to_have_attribute('data-theme','emerald')
 open_vault(p);assert accent()!=amber and nameColour()!=nameAmber and semantic()==gain and terminal()['Art']==art['Art'] and brand()==brand_backdrop and edge()!=accent()
 appearance();palette('cyan')
 p.locator('#quantLanguage').select_option('bn')
 p.locator('#quantDensity').select_option('compact')
 intensity=p.locator('#quantColourDensity')
 intensity.press('Home')
 expect(p.locator('#quantColourValue')).to_have_text('0%')
 p.reload();open_vault(p)
 expect(p.locator('#quantNavLibrary')).to_have_text('স্ট্র্যাটেজি লাইব্রেরি')
 low=accent();darkness=float(terminal()['Intensity']);assert low!=amber and semantic()==gain and brand()==brand_backdrop
 appearance()
 expect(p.locator('#quantTheme input[value=cyan]')).to_be_checked()
 expect(p.locator('#quantDensity')).to_have_value('compact')
 expect(intensity).to_have_value('0')
 intensity.press('End')
 expect(p.locator('#quantColourValue')).to_have_text('100%')
 open_vault(p)
 assert accent()!=low and semantic()==gain and float(terminal()['Intensity'])>darkness
 expect(p.locator('html')).to_have_attribute('data-density','compact')
 appearance()
 p.locator('#quantLanguage').select_option('hi')
 expect(p.locator('#quantSettingsHeading')).to_have_text('सेटिंग्स')
 p.locator('#quantAppearanceReset').click()
 expect(p.locator('#quantDensity')).to_have_value('cozy')
 expect(p.locator('#quantTheme input[value=amber]')).to_be_checked()
 expect(intensity).to_have_value('50')
 p.locator('#quantAppearance').screenshot(path=str(output/'strategy-appearance-settings.png'),animations='disabled',
  style='header.top,#gbQuickBar,#bnav,#quantCopilot{visibility:hidden!important}')
 open_vault(p)
 assert accent()==amber
 expect(p.locator('#libraryItems .vault-strategy')).to_have_count(3)
 expect(p.locator('#libraryCount')).to_have_text('3')
 p.locator('#t-pre').screenshot(path=str(output/'strategy-terminal-colours.png'),animations='disabled',
  style='header.top,#gbQuickBar,#bnav,#quantCopilot{visibility:hidden!important}')
 assert p.locator('#t-pre #deskPaper').count()==0
 assert p.evaluate('document.documentElement.scrollWidth <= innerWidth')
 p.locator('#libraryFolderStrip').get_by_role('button',name=re.compile('Bank Nifty setup')).click()
 expect(p.locator('#libraryCount')).to_have_text('1 of 3')
 expect(p.locator('#libraryFolder')).to_have_value('Bank Nifty setup')
 metrics=p.locator('#libraryItems .vault-strategy:visible .vault-backtest-stats')
 expect(metrics).to_contain_text('₹3,090')
 expect(metrics).to_contain_text('₹260')
 expect(metrics).to_contain_text('64%')
 expect(p.locator('#libraryItems .vault-strategy:visible .vault-backtest-window')).to_contain_text(
  '2026-01-05 to 2026-02-06 · 25 trades')
 p.evaluate('document.fonts.ready')
 p.locator('#t-pre').screenshot(path=str(output/'strategy-library-folders.png'),animations='disabled',
  style='header.top,#gbQuickBar,#bnav,#quantCopilot{visibility:hidden!important}')
 p.locator('#libraryFolderStrip').get_by_role('button',name=re.compile('All strategies')).click()

 p.locator('#librarySearch').fill('nifty 50')
 expect(p.locator('#libraryCount')).to_have_text('1 of 3')
 expect(p.locator('#libraryItems .vault-strategy:visible')).to_contain_text('BB Breakout + RSI')
 expect(p.locator('#libraryItems .vault-strategy:visible')).to_contain_text('−₹2,090')
 p.locator('#libraryVisibility').select_option('private')
 expect(p.locator('#libraryNoMatch')).to_be_visible()
 p.locator('#librarySearch').fill('');expect(p.locator('#libraryCount')).to_have_text('2 of 3')
 p.locator('#libraryVisibility').select_option('all');p.locator('#librarySearch').fill(rows[0]['code'])
 expect(p.locator('#libraryItems .vault-strategy:visible')).to_contain_text('BB CE 500')
 p.locator('#librarySearch').fill('')
 def row(name):return p.locator('#libraryItems .vault-strategy').filter(has=p.get_by_role("heading",level=5,name=re.compile(r"^(?:★ )?"+re.escape(name)+r"$")))
 def reveal(name):
  r=row(name)
  if not r.locator('.vault-card-more').evaluate('(d)=>d.open'):r.locator('summary').click()
  return r
 r=reveal('BB CE 500')
 r.get_by_role('button',name='Copy code').click();expect(p.locator('#libraryStatus')).to_have_text('Code copied')
 assert p.evaluate('navigator.clipboard.readText()')==rows[0]['code']
 n=len(seen);p.once('dialog',lambda d:d.dismiss());r.get_by_role('button',name='Make public').click()
 assert not match('/strategies/visibility',n)
 p.once('dialog',lambda d:d.accept());r.get_by_role('button',name='Make public').click()
 expect(row('BB CE 500').locator('.vault-privacy')).to_have_text('Public')
 assert match('/strategies/visibility',n)[-1][2]==dict(strategy_id=rows[0]['strategy_id'],is_public=True,visibility_revision=1)
 n=len(seen);r=reveal('BB CE 500');r.get_by_role('button',name='Review normalized strategy').click()
 expect(r.locator('.vault-review')).to_contain_text('Not a backtest')
 assert match('/strategies/review',n)[-1][2]==dict(strategy_id=rows[0]['strategy_id'],snapshot_hash=rows[0]['snapshot_hash'])
 r.get_by_role('button',name='Load settings').click();expect(p.locator('#libraryName')).to_have_value('BB CE 500')
 assert json.loads(p.locator('#librarySettings').input_value())==settings
 p.locator('#libraryDiscard').click();expect(p.locator('#libraryName')).to_have_value('')
 n=len(seen);p.locator('.vault-import summary').click();p.locator('#libraryCode').fill('123')
 p.locator('#libraryImport button').click();assert not match('/strategies/import',n)
 p.locator('#libraryCode').fill(rows[1]['code']);p.locator('#libraryImport button').click()
 expect(row('Imported strategy')).to_contain_text('Private')
 assert match('/strategies/import',n)[-1][2]=={'code':rows[1]['code']}
 n=len(seen);p.locator('#libraryName').fill('Review draft test');p.locator('#libraryInstrument').select_option('N50');p.locator('#librarySettings').fill(json.dumps(settings));p.locator('#librarySave button').first.click()
 expect(row('Review draft test')).to_contain_text('Private')
 assert match('/strategies/save',n)[-1][2]['settings']==settings
 n=len(seen);p.locator('#libraryRefresh').click();expect(p.locator('#libraryRefresh')).to_be_enabled()
 assert any(k=='/api/workspace/strategies/organization' and m=='GET' for k,m,*_ in seen[n:])
 n=len(seen);r=reveal('Imported strategy');p.once('dialog',lambda d:d.dismiss());r.get_by_role('button',name='Move to Trash').click();assert not match('/strategies/archive',n)
 p.once('dialog',lambda d:d.accept());r.get_by_role('button',name='Move to Trash').click();expect(r).to_have_count(0)
 assert match('/strategies/archive',n)[-1][2]['strategy_id']==str(uuid.UUID(int=4))
 n=len(seen);p.once('dialog',lambda d:d.accept('Mobile setups'));p.locator('#libraryNewFolder').click()
 expect(p.locator('#libraryFolder option').filter(has_text='Mobile setups')).to_have_count(1)
 assert match('/folders/create',n)[-1][2]=={'name':'Mobile setups'}
 r=reveal('Opening Range');r.get_by_label('Move to folder').select_option('Mobile setups')
 r.get_by_role('button',name='Move',exact=True).click();expect(row('Opening Range')).to_contain_text('Mobile setups')
 assert match('/strategies/organize',n)[-1][2]['folder']=='Mobile setups'
 p.locator('#libraryFolder').select_option('Mobile setups');expect(p.locator('#libraryCount')).to_have_text('1 of 4')
 p.locator('#libraryFolderManage summary').click()
 p.once('dialog',lambda d:d.accept('Opening tests'));p.locator('#libraryRenameFolder').click()
 expect(row('Opening Range')).to_contain_text('Opening tests')
 p.locator('#libraryFolder').select_option('Opening tests')
 p.once('dialog',lambda d:d.accept());p.locator('#libraryRemoveFolder').click()
 expect(p.locator('#libraryFolder option').filter(has_text='Opening tests')).to_have_count(0)
 expect(row('Opening Range')).not_to_contain_text('Opening tests')
 r=reveal('Opening Range');r.get_by_label('Private note').fill('Requires range confirmation')
 r.get_by_role('button',name='Save note').click();expect(row('Opening Range')).to_contain_text('Requires range confirmation')
 r=reveal('Opening Range');r.get_by_role('button',name='Pin strategy').click();expect(row('Opening Range')).to_contain_text('★')
 r=reveal('Opening Range');r.get_by_role('button',name='Duplicate strategy').click();expect(p.locator('#libraryItems h5',has_text='Opening Range copy')).to_have_count(1)
 p.locator('#libraryTrash').click();expect(p.locator('#libraryListTitle')).to_have_text('Trash')
 expect(row('Imported strategy')).to_contain_text('In Trash')
 row('Imported strategy').get_by_role('button',name='Restore to Library').click();expect(row('Imported strategy')).to_have_count(0)
 p.locator('#libraryTrash').click();expect(row('Imported strategy')).to_contain_text('Private')
 n=len(seen);row('BB CE 500').get_by_role('link',name='Open in Strategy Builder').click()
 expect(p.locator('#t-quant-builder')).to_be_visible();expect(p.locator('#builderName')).to_have_value('BB CE 500')
 assert match('/strategies/export',n)[-1][2]=={'strategy_id':rows[0]['strategy_id']}
 open_vault(p)
 n=len(seen);row('BB CE 500').get_by_role('button',name='Open in Backtest Results').click()
 expect(p.locator('#t-res')).to_be_visible();expect(p.locator('#quantResultsStatus')).to_contain_text(rows[0]['snapshot_hash'])
 backtest_art=terminal()['Art']
 assert '38df9d' in backtest_art and backtest_art!=art['Art']
 p.locator('#t-res').screenshot(path=str(output/'strategy-results-backdrop.png'),animations='disabled',
  style='header.top,#gbQuickBar,#bnav,#quantCopilot{visibility:hidden!important}')
 expect(p.locator('#quantResultsReport')).to_contain_text('Available trading days: unavailable')
 assert match('/backtest/coverage',n)[-1][2]==dict(strategy_id=rows[0]['strategy_id'],snapshot_hash=rows[0]['snapshot_hash'],archive_source='existing_archive')
 open_vault(p)
 n=len(seen);reveal('BB CE 500').get_by_role('button',name='Select for Paper / Live').click()
 expect(p.locator('#t-paper')).to_be_visible()
 expect(p.locator('#quantRunMode')).to_have_value('paper')
 expect(p.locator('#quantRunTemplate')).to_have_value('1')
 expect(p.locator('#quantRunTemplate option:checked')).to_contain_text(rows[0]['name'])
 assert match('/trading/templates',n) and not match('/trading/start',n)
 open_vault(p)
 p.set_viewport_size(dict(width=1440,height=950));assert p.evaluate('document.documentElement.scrollWidth <= innerWidth')
 p.screenshot(path=str(output/'strategy-vault-desktop-preview.png'),animations='disabled')
 p.locator('#libraryOpenCompare').click()
 expect(p.locator('#t-quant-compare')).to_be_visible()
 compare_art=terminal()['Art']
 assert '6aceff' in compare_art and len({compare_art,backtest_art,art['Art']})==3
 expect(p.locator('#t-pre')).to_be_hidden()
 expect(p.locator('#compareRun')).to_be_disabled()
 expect(p.locator('#compareChoices .compare-pick')).to_have_count(0)
 expect(p.locator('#compareForm input[type=checkbox]')).to_have_count(0)
 p.get_by_role('button',name='+ Add Strategies',exact=True).click()
 picker=p.locator('#compareBrowseDialog')
 picker.get_by_role('button',name='Bank Nifty setup →').click()
 picker.get_by_role('checkbox',name='BB CE 500 · BN · …000001').check()
 picker.get_by_role('button',name='← All folders').click()
 picker.get_by_role('button',name='Index research →').click()
 picker.get_by_role('checkbox',name='BB Breakout + RSI · N50 · …000002').check()
 expect(p.locator('#compareBrowseCount')).to_contain_text('2 to add')
 picker.screenshot(path=str(output/'strategy-folder-picker.png'),animations='disabled')
 p.get_by_role('button',name='Add selected',exact=True).click()
 expect(picker).to_be_hidden()
 expect(p.locator('#compareChoices .compare-pick')).to_have_count(2)
 p.get_by_role('button',name='Remove BB CE 500',exact=True).click()
 p.get_by_role('button',name='Remove BB Breakout + RSI',exact=True).click()
 expect(p.locator('#compareChoices .compare-pick')).to_have_count(0)
 search=p.get_by_role('searchbox',name='Add saved strategies')
 search.fill('Review universe')
 expect(p.locator('#compareMatches button')).to_have_count(8)
 expect(p.locator('#compareSearchStatus')).to_contain_text('Refine your search')
 search.fill('Review universe 119')
 p.get_by_role('button',name=re.compile('^Add Review universe 119')).click()
 expect(p.locator('#compareChoices .compare-pick')).to_have_count(1)
 p.get_by_role('button',name='Remove Review universe 119').click()
 expect(p.locator('#compareChoices .compare-pick')).to_have_count(0)
 search.fill(rows[0]['strategy_id'])
 p.get_by_role('button',name='Add BB CE 500 · BN · …000001',exact=True).click()
 expect(p.locator('#compareRun')).to_be_disabled()
 search.fill('BB Breakout')
 p.get_by_role('button',name='Add BB Breakout + RSI · N50 · …000002',exact=True).click()
 expect(p.locator('#compareChoices .compare-pick')).to_have_count(2)
 expect(p.locator('#compareMatches')).to_be_hidden()
 assert p.evaluate('getComputedStyle(document.body).backgroundImage')!=brand_backdrop
 assert all(v.strip()=='no-repeat' for v in p.evaluate('getComputedStyle(document.body).backgroundRepeat').split(','))
 p.get_by_role('spinbutton',name='Weight for BB CE 500').fill('2')
 p.locator('#compareFrom').fill('2026-01-19');p.locator('#compareTo').fill('2026-01-20')
 n=len(seen);p.locator('#compareRun').click()
 expect(p.get_by_role('heading',name='Portfolio analysis')).to_be_visible()
 assert p.locator('#compareRun').evaluate('(el)=>getComputedStyle(el).backgroundColor')==amber
 assert p.locator('#compareResult .compare-metrics dd').first.evaluate('(el)=>getComputedStyle(el).fontFamily').split(',')[0].strip('"')=='GB Numeric'

 expect(p.locator('#compareResult .compare-metrics').first).to_contain_text('₹70')
 assert len(match('/backtest/saved',n))==2 and not match('/trading/start',n)
 assert all(x[2]['normal_from']=='2026-01-19' and x[2]['normal_to']=='2026-01-20' and x[3]==uid for x in match('/backtest/saved',n))
 assert p.evaluate('document.documentElement.scrollWidth <= innerWidth')
 p.get_by_role('button',name='Drawdown',exact=True).click()
 expect(p.get_by_role('img',name='Drawdown by session, combined and per strategy')).to_be_visible()
 p.get_by_role('button',name='Daily P&L',exact=True).click()
 expect(p.get_by_role('img',name='Daily P&L by session, combined and per strategy')).to_be_visible()
 p.get_by_role('button',name='Expand chart').click()
 expect(p.locator('#compareChartDialog')).to_be_visible()
 expect(p.locator('#compareChartStage svg')).to_be_visible()
 p.get_by_role('button',name='Close',exact=True).click()
 expect(p.locator('#compareChartDialog')).to_be_hidden()
 with p.expect_download() as dl:
  p.get_by_role('button',name='Download 4K PNG').click()
 dl.value.save_as(output/'strategy-compare-4k-sample.png')
 file=dl.value.path()
 with file.open('rb') as f: header=f.read(24)
 assert header[:8]==b'\x89PNG\r\n\x1a\n' and struct.unpack('>II',header[16:24])==(3840,2160)

 p.locator('#compareFrom').fill('2026-01-05');p.locator('#compareTo').fill('2026-02-06')
 p.locator('#compareRun').click()
 expect(p.locator('#compareResult')).to_contain_text('25 common verified sessions')
 p.locator('#compareResult summary').filter(has_text='BB CE 500').click()
 p.locator('#compareResult').get_by_text('Daily P&L correlation',exact=True).click()
 p.set_viewport_size(dict(width=430,height=1100))
 p.locator('#compareResult').screenshot(path=str(output/'strategy-portfolio-analysis.png'),animations='disabled',
  style='header.top,#gbQuickBar,#bnav,#quantCopilot{visibility:hidden!important}')
 p.locator('#t-quant-compare').screenshot(path=str(output/'strategy-compare-backdrop.png'),animations='disabled',
  style='header.top,#gbQuickBar,#bnav,#quantCopilot{visibility:hidden!important}')
 p.locator('#compareGoLibrary').click();expect(p.locator('#t-pre')).to_be_visible()
 assert terminal()['Art']==art['Art'] and edge()==default_edge
 p.locator('#librarySelect').click()
 p.get_by_role('button',name='Select folder Bank Nifty setup').click()
 p.get_by_role('checkbox',name='Select strategy BB Breakout + RSI · …000002').check()
 expect(p.locator('#libraryBulkCount')).to_contain_text('1 strategies · 1 folders')
 p.locator('#t-pre').screenshot(path=str(output/'strategy-library-select.png'),animations='disabled',
  style='header.top,#gbQuickBar,#bnav,#quantCopilot{visibility:hidden!important}')
 p.get_by_role('button',name='Compare Backtests',exact=True).click()
 expect(p.get_by_role('radio',name='Compare Backtests')).to_be_checked()
 expect(p.locator('#compareChoices .compare-pick')).to_have_count(2)
 expect(p.locator('#compareChoices input[type=number]')).to_have_count(0)
 p.get_by_role('button',name='Run compare backtests').click()
 expect(p.get_by_role('table',name='Individual strategy results')).to_be_visible()
 expect(p.get_by_role('img',name='Equity by session, per strategy')).to_be_visible()
 expect(p.get_by_role('heading',name='Portfolio analysis')).to_have_count(0)
 p.locator('#compareGoLibrary').click();expect(p.locator('#t-pre')).to_be_visible()
 p.get_by_role('button',name='Done',exact=True).click()
 p.locator('#librarySelect').click()
 p.get_by_role('button',name='Select folder Index research').click()
 p.get_by_role('checkbox',name='Select strategy Imported strategy · …000004').check()
 p.once('dialog',lambda dialog:dialog.accept())
 p.get_by_role('button',name='Delete selected').click()
 expect(p.locator('#libraryStatus')).to_contain_text('1 moved to Trash · 1 folders removed')
 p.locator('#libraryFolder').select_option('#unfiled')
 expect(p.locator('.vault-strategy:visible').filter(has_text='BB Breakout + RSI')).to_be_visible()
 p.locator('#libraryTrash').click()
 expect(p.locator('.vault-strategy:visible').filter(has_text='Imported strategy')).to_be_visible()

 p.locator('#librarySearch').fill('secret search');p.locator('#quantSignOut').click()
 expect(p.locator('#libraryItems')).to_be_empty();expect(p.locator('#librarySearch')).to_have_value('')
 assert errors==[],errors
 print('PASS: actual Quant Lab shell with mocked API: mobile and desktop; search, visibility filter, clipboard, make public cancel/confirm, review, load/discard, import validation, save, refresh, archive cancel/confirm, exact Builder/Results/Paper navigation, sign-out state reset, folders, portfolio charts and no order request')
