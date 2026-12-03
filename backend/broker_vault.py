"""Compatibility entry point; implementation lives in gb_backend.security.broker_vault."""
import importlib as _importlib
import sys as _sys

if __name__ == "__main__":
    import runpy as _runpy
    _runpy.run_module("gb_backend.security.broker_vault", run_name="__main__", alter_sys=True)
else:
    _sys.modules[__name__] = _importlib.import_module("gb_backend.security.broker_vault")
