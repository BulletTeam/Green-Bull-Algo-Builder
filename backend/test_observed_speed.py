import unittest
from datetime import date, timedelta
from gb_backend.ai.observed_speed import measure
from gb_backend.ai.instrument_research import summarize
from gb_backend.ai.portfolio_positions import analyze
from test_portfolio_positions import result


class ObservedSpeedTests(unittest.TestCase):
    def test_calendar_time_and_missing_sessions(self):
        points = [("2026-12-04","100"), ("2026-12-07","101"), ("2026-12-08","102.01")]
        r=measure(points)
        self.assertEqual(r["basis"],"calendar_day")
        now=r["windows"]["1"]
        self.assertEqual(now["return_bps"],"100.0000")
        self.assertEqual(now["bps_per_unit"],"100.0000")
        self.assertEqual(now["prior_bps_per_unit"],"33.3333")
        self.assertEqual(now["pace_change"],"66.6667")
        self.assertIsNone(r["windows"]["5"])
        self.assertFalse(r["forecast"])

    def test_elapsed_minutes_and_decline(self):
        t=1796976000000
        r=measure([(t,"100"),(t+300000,"98")],resolution="minute")["windows"]["1"]
        self.assertEqual(r["value_change"],"-2.0000")
        self.assertEqual(r["elapsed_units"],5)
        self.assertEqual(r["bps_per_unit"],"-40.0000")
        self.assertEqual(r["direction"],"down")
        self.assertIsNone(r["pace_change"])

    def test_invalid_and_short(self):
        self.assertEqual(measure([])["state"],"insufficient_observations")
        for series in (
            [("20261211","1")],
            [("2026-12-11","0")],
            [("2026-12-11","NaN")],
            [("2026-12-11",False)],
            [("2026-12-11","100"),("2026-12-11","120")],
            [("2026-12-11","100"),("2026-12-10","120")],
        ):
            with self.subTest(series=series),self.assertRaises(ValueError):
                measure(series)

    def test_portfolio_reprices_fixed_positions_at_matching_closes(self):
        members=[dict(exchange="NSE",symbol=s,weight="1") for s in ("A","B")]
        positions=[dict(instrument="NSE:A",quantity="2",entry_price="100",sector=None),
                   dict(instrument="NSE:B",quantity="1",entry_price="100",sector=None)]
        # B has no Dec 10 mark, so the basket compares Dec 9 to Dec 11,
        # including cash and not filling the missing observation.
        days=["2026-12-09","2026-12-10","2026-12-11"]
        a=result("A",list(zip(days,[100,111,120])))
        b=result("B",[(days[0],100),(days[2],100)])
        out=analyze(members,[a,b],dict(cash="100",positions=positions,scenarios=[]))
        speed=out["performance"]["observed_speed"]["windows"]["1"]
        self.assertEqual(speed["observations"],2)
        self.assertEqual(speed["elapsed_units"],2)
        self.assertEqual(speed["value_change"],"40.0000")
        self.assertEqual(speed["bps_per_unit"],"500.0000")

    def test_instrument_uses_the_same_endpoint_arithmetic(self):
        days=[date(2026,12,1)+timedelta(days=i) for i in range(21)]
        data=[dict(day=d.isoformat(),open=x,high=x,low=x,close=x) for d,x in zip(days,range(100,121))]
        r=summarize(data)["observed_speed"]
        self.assertEqual(r["windows"]["20"]["return_bps"],"2000.0000")
        self.assertEqual(r["windows"]["20"]["bps_per_unit"],"100.0000")
        self.assertFalse(r["execution_eligible"])
