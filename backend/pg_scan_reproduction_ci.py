"""Disposable retained scanner inputs and owner-scope acceptance; no provider."""
import os
from starlette.testclient import TestClient
from gb_backend.database.pg_market import instrument,daily_observation,report,apply_plan
from gb_backend.ai.scan_reproduction import reproduce
from desk_identity_api import create_app


def exercise_scan_reproduction(pools,root,auth,fixture_password):
    if os.environ.get('GB_PG_DISPOSABLE')!='yes':
        raise RuntimeError('disposable integration fixture required')
    first=instrument('INEREP010011','SCANREPROA');second=instrument('INEREP010012','SCANREPROB')
    def row(day,close,when,volume):
        return daily_observation(second,day,100,110,90,close,volume,when,104,0,0,None,None)
    plan=dict(version=1,kind='daily',instruments=[first,second],start='2026-01-01',end='2026-01-06',observations=[
        row('2026-01-05',105,'2026-01-06T18:00:00+05:30',1000),row('2026-01-06',105,'2026-01-06T18:00:00+05:30',None)])
    assert apply_plan(pools['ingest'],plan,report(plan)['sha256'])['state']=='imported'
    origin='https://desk.example';scan='/api/workspace/scans'
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={'Origin':origin}) as c:
        def sign_in(name):
            assert c.post('/api/auth/login',json={'username':name,'password':fixture_password}).status_code==200
        def sign_out():assert c.post('/api/auth/logout',json={}).status_code==200
        sign_in('alice')
        criteria=dict(exchange='NSE',as_of=None,timeframe='daily',symbols=['SCANREPROA','SCANREPROB'],
                      filters=dict(left=dict(field='close',offset=0),op='gt',right=dict(number='100')))
        response=c.post(scan+'/save',json=dict(name='Exact reproduction fixture',criteria=criteria));assert response.status_code==200,response.text
        saved=response.json();request=dict(scan_id=saved['scan_id'],criteria=None,after=None)
        answer=c.post(scan+'/run',json=request);assert answer.status_code==200,answer.text;page=answer.json()
        assert page['counts']==dict(match=1,no_match=0,unknown=1),page
        body=dict(request,expected_page_sha256=page['evidence_sha256'])
        got=c.post(scan+'/reproduction',json=body);assert got.status_code==200,got.text
        assert reproduce(got.json()['export_json'])['evaluated_page']==page
        # Actual disposable retained correction, no substitution for the older hash.
        revision=dict(version=1,kind='daily',instruments=[second],start='2026-01-06',end='2026-01-06',
                      observations=[row('2026-01-06',106,'2026-01-07T18:00:00+05:30',None)])
        assert apply_plan(pools['ingest'],revision,report(revision)['sha256'])['state']=='imported'
        stale=c.post(scan+'/reproduction',json=body)
        assert stale.status_code==400 and stale.json()['error']=='scan_changed_refresh',stale.text
        fresh=c.post(scan+'/run',json=request).json();assert fresh['evidence_sha256']!=page['evidence_sha256']
        new=c.post(scan+'/reproduction',json=dict(request,expected_page_sha256=fresh['evidence_sha256']))
        assert new.status_code==200,new.text;assert reproduce(new.json()['export_json'])['evaluated_page']==fresh
        historical=dict(criteria,as_of='2026-01-06');histrequest=dict(scan_id=None,criteria=historical,after=None)
        hist=c.post(scan+'/run',json=histrequest).json();assert next(x for x in hist['items'] if x['symbol']=='SCANREPROB')['close']=='105.00000000'
        exported=c.post(scan+'/reproduction',json=dict(histrequest,expected_page_sha256=hist['evidence_sha256']))
        assert exported.status_code==200,exported.text;assert reproduce(exported.json()['export_json'])['evaluated_page']==hist
        sign_out();sign_in('bob')
        assert c.post(scan+'/reproduction',json=dict(request,expected_page_sha256=fresh['evidence_sha256'])).status_code==404
        sign_out();sign_in('alice')
        assert c.post(scan+'/archive',json=dict(scan_id=saved['scan_id'])).status_code==200
        assert c.post(scan+'/reproduction',json=dict(request,expected_page_sha256=fresh['evidence_sha256'])).status_code==404
        sign_out()
    print('EXACT SCAN REPRODUCTION PG PASS: actual retained correction rejects prior page, historical pre-acquisition cutoff preserved, foreign and archive denied',flush=True)
