"""Explicit server-only long saved Backtest artifact policy.

These experimental bounds do not alter public/default admission or database
quota. A trusted successful preparation and current source guard remain
required; this object cannot certify coverage or production capacity.
"""
from dataclasses import asdict,dataclass
from .backtest_long_input_policy import LongInputPolicy
from . import backtest_trade_pages as trades
from .pg_backtest_model_snapshots import MAX_PAYLOAD,MAX_FRAMES

MAX_INTERNAL_CHART_ARCHIVE_BYTES=128*1024*1024

# A previous 731-calendar-day synthetic case produced 523 trades and 2,092
# charts, with 281,930,135 canonical bytes and 72,488,209 bytes in the legacy
# single compressed map. Round the measured raw value up to the next MiB.
# Compression of separate pages has NOT yet been measured for that workload;
# 96 MiB and 256 pages are explicit disposable test budgets, not evidence of
# capacity. The existing independent PostgreSQL quota must also admit it.
WIDE_CHART_FIXTURE_PROFILE="synthetic-731d-523t-2092c-v1"
WIDE_CHART_FIXTURE_MEASURED_RAW=281_930_135
WIDE_CHART_FIXTURE_RAW_LIMIT=((WIDE_CHART_FIXTURE_MEASURED_RAW+1024*1024-1)//(1024*1024))*1024*1024
WIDE_CHART_FIXTURE_PACKED_LIMIT=96*1024*1024
WIDE_CHART_FIXTURE_PAGE_LIMIT=256


@dataclass(frozen=True,slots=True)
class LongSavedBacktestPolicy:
    input:LongInputPolicy
    max_report_bytes:int
    max_summary_bytes:int
    max_trades:int
    max_archive_bytes:int
    max_charts:int
    max_legs_per_trade:int
    max_model_payload_bytes:int
    max_model_frames:int
    wide_chart_fixture_profile:str|None=None

    def __post_init__(self):
        fixture=self.wide_chart_fixture_profile
        if fixture is not None and (
                type(fixture) is not str or fixture!=WIDE_CHART_FIXTURE_PROFILE or
                type(self.input) is not LongInputPolicy or self.input.calendar_days not in (731,732) or
                type(self.max_trades) is not int or not 1<=self.max_trades<=523 or
                type(self.max_charts) is not int or not 1<=self.max_charts<=2092 or
                type(self.max_legs_per_trade) is not int or not 1<=self.max_legs_per_trade<=4):
            raise ValueError("invalid disposable wide chart fixture policy")
        archive_limit=(MAX_INTERNAL_CHART_ARCHIVE_BYTES if fixture is None
                       else WIDE_CHART_FIXTURE_RAW_LIMIT)
        if (type(self.input) is not LongInputPolicy or
                any(type(v) is not int for v in (self.max_report_bytes,self.max_summary_bytes,self.max_trades,
                    self.max_archive_bytes,self.max_charts,self.max_legs_per_trade,
                    self.max_model_payload_bytes,self.max_model_frames)) or
                not 2<=self.max_report_bytes<=trades.MAX_REPORT_BYTES or
                not 2<=self.max_summary_bytes<=min(trades.MAX_SUMMARY_BYTES,self.max_report_bytes) or
                not 1<=self.max_trades<=100*self.input.calendar_days or
                not 1<=self.max_archive_bytes<=archive_limit or
                not 1<=self.max_legs_per_trade<=24 or
                not 1<=self.max_charts<=self.max_trades*self.max_legs_per_trade or
                not 1<=self.max_model_payload_bytes<=MAX_PAYLOAD or
                not 1<=self.max_model_frames<=MAX_FRAMES):
            raise ValueError("invalid internal long Backtest artifact policy")

    def receipt(self):
        data=asdict(self)
        # Existing durable jobs retain byte-identical canonical receipts.
        if self.wide_chart_fixture_profile is None:
            del data["wide_chart_fixture_profile"]
        return data

    def chart_stage_limits(self):
        if self.wide_chart_fixture_profile is None:
            return {}
        return dict(max_packed_bytes=WIDE_CHART_FIXTURE_PACKED_LIMIT,
                    max_pages=WIDE_CHART_FIXTURE_PAGE_LIMIT)

    def page_limits(self):
        return {k:getattr(self,k) for k in ("max_archive_bytes","max_charts","max_legs_per_trade","max_trades")}

    def validate_report(self,report):
        """Fail closed on exact UTF-8 report, trade, summary and chart count.

        The existing stage helpers independently verify these limits and the
        actual immutable page payloads. Nothing is truncated or published here.
        """
        result=report.get("result")
        if type(result) is not dict or type(result.get("trades")) is not list or len(result["trades"])>self.max_trades:
            raise ValueError("internal long Backtest trade budget exceeded")
        chart_count=0
        for trade in result["trades"]:
            if type(trade) is not dict:raise ValueError("invalid completed trade")
            legs=trade.get("legs") if trade.get("basket") else [trade]
            if type(legs) is not list or not 1<=len(legs)<=self.max_legs_per_trade:
                raise ValueError("internal long Backtest leg budget exceeded")
            chart_count+=len(legs)
        if chart_count>self.max_charts:
            raise ValueError("internal long Backtest chart count budget exceeded")
        witness=trades._witness(report,self.max_report_bytes)
        summary=dict(report,result={k:v for k,v in result.items() if k!="trades"})
        trades._summary_bytes(summary,self.max_summary_bytes)
        return witness
