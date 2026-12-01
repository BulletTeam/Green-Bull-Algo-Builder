"""Offline smoke checks for rebuilt GB-QAI V4; no broker or LLM API calls."""
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent


def main():
    with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, {
        'GB_HOME': home, 'GB_DATA_DIR': home, 'HOME': home
    }):
        spec = importlib.util.spec_from_file_location('gb_combined', ROOT / 'builder' / 'algo_builder.py')
        gb = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = gb
        spec.loader.exec_module(gb)
        for name in ('UnifiedGreenBullAI', 'route_intent', 'ai_api',
                     'dc_summary', 'db_refresh_universe', 'bc_activate'):
            assert callable(getattr(gb, name)), name
        assert gb.route_intent('how guide manual')['primary'] == 'APP_GUIDE'
        ai = gb.UnifiedGreenBullAI('offline-test-only')
        result = ai.run('how guide manual', {'active_tab': 'data'}, remember=False)
        assert result['ok'] and result['verdict'] == 'GUIDE', result
        assert result.get('summary_bn')
        with patch.dict(gb.DATA, {'src': {'demo': True}, 'D': None}):
            result = ai.run('nifty option expiry', {'capital': 100000}, remember=False)
        assert result['demo_blocked'] is True, result
        assert result['verdict'] is None and result['execution_plan'] is None, result
        assert gb._ai_polish('risk 10', {'risk': 10}, None,
                             lambda *a: 'risk 999') == ('risk 10', False)
        print('INTEGRATED V4 OFFLINE SMOKE PASS')


if __name__ == '__main__':
    main()
