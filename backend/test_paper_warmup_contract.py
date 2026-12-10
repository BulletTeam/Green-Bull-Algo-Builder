"""Completed-minute warm-up gates shared by Paper and Live preparation."""
from datetime import date,datetime,timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import sys
import unittest
from desk_auth import Denied
from groww_paper_candles import IST
from gb_backend.strategy.pg_paper_start import PostgresWarmup,validate_warmup

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"builder"))
import algo_builder as gb


class PaperWarmupContractTests(unittest.TestCase):
    def setUp(self):
        self.today=date(2026,12,3)
        day=gb.day_int(self.today.isoformat())
        self.days=[day-7,day-6,day-3,day-2,day-1]
        self.D=self.dataset(self.days)

    def dataset(self,days):
        t=gb.np.concatenate([gb.np.arange(d*1440+555,d*1440+930,dtype="int64") for d in days])
        prices=gb.np.full(len(t),24000.)
        return SimpleNamespace(base=1,t=t,o=prices.copy(),h=prices+1,l=prices-1,c=prices.copy(),v=gb.np.ones(len(t)))

    def test_complete_past_sessions_and_no_current_or_future_bars(self):
        validate_warmup(gb,self.D,self.today,"2026-11-03")
        for extra in (self.days[-1]+1,self.days[-1]+2):
            with self.assertRaises(Denied):
                validate_warmup(gb,self.dataset(self.days+[extra]),self.today,"2026-11-03")
        with self.assertRaises(Denied):
            validate_warmup(gb,self.dataset([d-8 for d in self.days]),self.today,"2026-11-03")
        self.D.t[10]=self.D.t[9]
        with self.assertRaises(Denied):
            validate_warmup(gb,self.D,self.today,"2026-11-03")

    def test_unknown_volume_and_invalid_price_geometry(self):
        self.D.v[0]=gb.np.nan
        with self.assertRaises(Denied):
            validate_warmup(gb,self.D,self.today,"2026-11-03")
        self.D.v[0]=1
        self.D.h[0]=self.D.o[0]-1
        with self.assertRaises(Denied):
            validate_warmup(gb,self.D,self.today,"2026-11-03")

    def test_reader_and_clock_binding(self):
        with self.assertRaises(ValueError):
            PostgresWarmup(SimpleNamespace(service="ingest"))
        pool=SimpleNamespace(service="reader")
        with self.assertRaises(Denied):
            PostgresWarmup(pool,clock=lambda:datetime(2026,12,3,9,20))("N50")
        loader=PostgresWarmup(pool,clock=lambda:datetime(2026,12,3,9,20,tzinfo=IST))
        def fixture(pool,scope,*,today):
            return gb,self.D,dict(state="stored_history",scope=scope,spot_rows=len(self.D.t),
                                  option_rows=0,live=False,execution_eligible=False)
        with patch("gb_backend.database.builder_history.load_builder_dataset",side_effect=fixture):
            self.assertIs(loader("N50")[1],self.D)
        with patch("gb_backend.database.builder_history.load_builder_dataset",return_value=(gb,self.D,{"state":"stored_history"})):
            with self.assertRaises(Denied):
                loader("N50")


if __name__=="__main__":unittest.main()
