import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import market_sync as m


class SyncTests(unittest.TestCase):
    def test_tasks_without_credentials(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual([n for n, _ in m.tasks(Path(d), {}, '2026-12-01')], ['equity'])

    def test_tasks_both_providers(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            for f in ('upstox_token.txt', 'dhan_manifest.json'):
                (home / f).touch()
            names = [n for n, _ in m.tasks(home, {'DHAN_ACCESS_TOKEN': 'fake'}, '2026-12-01')]
            self.assertEqual(names, ['upstox_spot', 'upstox_futures', 'upstox_options', 'dhan', 'equity'])

    def test_due_and_catchup(self):
        state = {'equity': {'date': '2026-12-01', 'status': 'command_exited_zero'}}
        self.assertFalse(m.due('equity', state, '2026-12-01'))
        self.assertTrue(m.due('equity', state, '2026-12-02'))
        self.assertTrue(m.due('equity', state, '2026-12-01', True))
        self.assertTrue(m.due('dhan', state, '2026-12-01'))
        state['equity']['status'] = 'command_failed'
        self.assertTrue(m.due('equity', state, '2026-12-01'))

    def test_state_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'state.json'
            self.assertEqual(m.load_state(path), {})
            m.save_state(path, {'equity': {'status': 'paused_low_storage'}})
            self.assertEqual(m.load_state(path)['equity']['status'], 'paused_low_storage')
            self.assertFalse(path.with_suffix('.tmp').exists())

    def test_low_space_prevents_start(self):
        with patch.object(m, 'free_enough', return_value=False), patch.object(m.subprocess, 'Popen') as popen:
            self.assertEqual(m.run_guarded([], Path('.'), {}), 'paused_low_storage')
            popen.assert_not_called()

    def test_low_space_stops_running_process(self):
        with patch.object(m, 'free_enough', side_effect=[True, False]), patch.object(m.subprocess, 'Popen') as popen, patch.object(m.os, 'killpg') as kill:
            popen.return_value.poll.return_value = None
            popen.return_value.pid = 123
            self.assertEqual(m.run_guarded([], Path('.'), {}), 'paused_low_storage')
            kill.assert_called_once_with(123, m.signal.SIGINT)

    def test_exit_status(self):
        with patch.object(m, 'free_enough', return_value=True), patch.object(m.subprocess, 'Popen') as popen:
            for rc, expected in [(0, 'command_exited_zero'), (1, 'command_failed')]:
                popen.return_value.poll.return_value = rc
                self.assertEqual(m.run_guarded([], Path('.'), {}), expected)


if __name__ == '__main__':
    unittest.main()
