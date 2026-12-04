"""Compose existing owner-scoped workspace capabilities, no new authority."""
from . import shared
from .portfolio import PortfolioMixin
from .accounts import AccountsMixin
from .execution import ExecutionMixin
from .kotak import KotakMixin
from .trading import TradingMixin
from .charts import ChartsMixin
from .groww import GrowwMixin
from .run_diagnostics import RunDiagnosticsMixin

class WorkspaceMixin(PortfolioMixin, AccountsMixin, ExecutionMixin, KotakMixin, TradingMixin, ChartsMixin, GrowwMixin, RunDiagnosticsMixin):
    pass

# Historical imports and monkeypatches resolve to the same shared module.
shared.WorkspaceMixin = WorkspaceMixin
