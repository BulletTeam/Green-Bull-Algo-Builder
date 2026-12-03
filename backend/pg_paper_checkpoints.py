"""Compatibility entry point; implementation lives in gb_backend.strategy.pg_paper_checkpoints."""
import importlib as _importlib
import sys as _sys

if __name__ == "__main__":
    import runpy as _runpy
    _runpy.run_module("gb_backend.strategy.pg_paper_checkpoints", run_name="__main__", alter_sys=True)
else:
    _sys.modules[__name__] = _importlib.import_module("gb_backend.strategy.pg_paper_checkpoints")
