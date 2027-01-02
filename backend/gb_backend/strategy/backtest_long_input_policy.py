"""Explicit server-internal benchmark capacity; no HTTP/public admission.

The current ceiling describes the measured synthetic fixture only. It is
not an admitted production limit or a universal two-year archive capacity.
Every real SQL query retains existing per-partition caps.
"""
from dataclasses import dataclass

# Structural date limit only. Runtime capacity requires an independently
# completed, matching profile for the exact admitted policy.
MAX_LONG_BACKTEST_CALENDAR_DAYS = 822
# Existing measured series-row ceiling remains unchanged.
MAX_LONG_SERIES_ROWS = 732*375

@dataclass(frozen=True, slots=True)
class LongInputPolicy:
    calendar_days: int
    partition_days: int
    max_raw_option_rows: int
    max_series: int
    max_source_payload_bytes: int
    max_typed_payload_bytes: int
    max_series_rows: int

    def __post_init__(self):
        limits = ((self.calendar_days, MAX_LONG_BACKTEST_CALENDAR_DAYS), (self.partition_days, 31),
                  (self.max_raw_option_rows, 6_000_000), (self.max_series, 1600),
                  (self.max_source_payload_bytes, 512*1024*1024),
                  (self.max_typed_payload_bytes, 128*1024*1024),
                  (self.max_series_rows, MAX_LONG_SERIES_ROWS))
        if any(type(value) is not int or not 1 <= value <= limit for value,limit in limits):
            raise ValueError("invalid internal long source capacity")
        if self.partition_days > self.calendar_days or self.max_series_rows > self.max_raw_option_rows:
            raise ValueError("invalid internal long source capacity")
