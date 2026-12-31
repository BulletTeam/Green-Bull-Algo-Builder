"""Historical same-expiry curve diagnostics; no external quotes or execution."""
from datetime import datetime
from decimal import Decimal as D
from unittest import TestCase
from gb_backend.ai.derivative_research import historical_research,_engine
from gb_backend.ai.research_evidence import canonical
from test_market_workbench import bundle,BASE,DAY,EXP,sample


class CurveDiagnosticsTests(TestCase):
    def test_explicit_iv_skew_same_minute_and_parity_forward_identity(self):
        b=bundle();engine=_engine();b['items'][0]['sample']['rows'][-1]=(BASE+3,5,8,4,7,10,None)
        # Distinct strike, known model premium for observed-close inversion.
        c=dict(symbol='FIXTURE-102-CE',expiry=EXP,strike='102',option_type='CE')
        time=(datetime.fromisoformat(EXP+'T15:30:00+05:30')-datetime.fromisoformat(DAY+'T09:17:00+05:30')).total_seconds()/(365*86400)
        price=float(engine.bs_price(101,102,time,.3,'CE',r=.05))
        b['items'].append(dict(contract=c,sample=sample([(BASE+1,price,price,price,price,10,100),(BASE+2,price,price,price,price,10,110)])))
        r=historical_research(b,dict(iv_pct='20',rate_pct='5'),engine=engine)
        a=r['selected_curve_diagnostics'];self.assertFalse(any(a[k] for k in ['provider_iv','observed_forward_quote','multi_expiry_term_structure','point_in_time_verified','live','execution_eligible']))
        s=a['skew'][0];self.assertEqual((s['exact_minute_pairs'],s['model_iv_pairs'],s['unavailable_pairs']),(1,1,0))
        p=s['latest'];self.assertEqual(p['close_time'],DAY+'T09:17:00+05:30')
        self.assertAlmostEqual(float(p['right_model_implied_iv_pct']),30,places=4)
        self.assertEqual(D(p['right_minus_left_iv_pp']),D(p['right_model_implied_iv_pct'])-D(p['left_model_implied_iv_pct']))
        f=a['parity_implied_forward'][0];self.assertEqual(f['exact_minute_pairs'],3)
        # Latest pair lacks spot: forward uses matched contracts only; carry unknown.
        fp=f['latest'];self.assertEqual(fp['close_time'],DAY+'T09:19:00+05:30');years=(datetime.fromisoformat(EXP+'T15:30:00+05:30')-datetime.fromisoformat(DAY+'T09:19:00+05:30')).total_seconds()/(365*86400)
        self.assertAlmostEqual(float(fp['parity_implied_forward']),100+2*float((D('.05')*D(str(years))).exp()),places=7)
        self.assertIsNone(fp['model_spot_carry_forward'])
        self.assertEqual(r['evidence_sha256'],canonical({k:v for k,v in r.items() if k!='evidence_sha256'})[1])

    def test_nonmatching_strikes_and_no_spot_iv_unavailable(self):
        b=bundle();b['spot']=sample(b['spot']['rows'][:1]);b['items'].append(dict(contract=dict(symbol='FIXTURE-102-CE',expiry=EXP,strike='102',option_type='CE'),
            sample=sample([(BASE+1,5,5,5,5,10,100),(BASE+2,5,5,5,5,10,100)])))
        a=historical_research(b,dict(iv_pct='20',rate_pct='5'))['selected_curve_diagnostics']
        s=a['skew'][0];self.assertEqual((s['exact_minute_pairs'],s['model_iv_pairs'],s['unavailable_pairs']),(1,0,1));self.assertIsNone(s['latest'])
        # A single expiry report does not manufacture a forward quote or cross-expiry curve.
        self.assertFalse(a['observed_forward_quote'] or a['multi_expiry_term_structure'])
