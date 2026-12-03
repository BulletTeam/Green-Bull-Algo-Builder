"""Compatibility module; see gb_backend.workspace for split services."""
import sys as _sys
from gb_backend.workspace.facade import shared as _shared
_sys.modules[__name__] = _shared
