"""Guardian main loop: local immutable conflict must not starve independent notices."""
import sys
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock,call,patch

from gb_backend.reliability import guardian


class GuardianCycleDeliveryTests(TestCase):
    def _exercise(self,incident_error,*,cycles=1,periodic_error=None):
        stop=Mock()
        stop.is_set.side_effect=[False]*cycles+[True]
        pools={k:Mock() for k in ("identity","reader","workspace")}
        modules={
            "pg_provision":SimpleNamespace(DEFAULT_DIR=Path("."),credentials=lambda *_:{k:"fixture" for k in pools}),
            "credential_vault":SimpleNamespace(LocalVault=lambda _:object()),
            "pg_runtime":SimpleNamespace(RuntimePool=lambda service,*a,**kw:pools[service]),
        }
        periodic_inputs=[];recovery_inputs=[]
        def periodic(identity,workspace,cursors):
            self.assertIs(identity,pools["identity"]);self.assertIs(workspace,pools["workspace"])
            periodic_inputs.append(dict(cursors))
            if periodic_error is not None:raise periodic_error
            return {"reports":len(periodic_inputs)}
        def recovery(identity,workspace,cursors):
            self.assertIs(identity,pools["identity"]);self.assertIs(workspace,pools["workspace"])
            recovery_inputs.append(dict(cursors))
            return {"action":len(recovery_inputs)}
        with ExitStack() as stack:
            stack.enter_context(patch.dict(sys.modules,modules))
            stack.enter_context(patch("fcntl.flock"))
            for name,replacement in (("os.open",Mock(return_value=123)),("os.close",Mock()),("signal.signal",Mock())):
                stack.enter_context(patch("gb_backend.reliability.guardian."+name,replacement))
            hooks={}
            for name,kwargs in (
                ("Event",dict(return_value=stop)),("private_dir",dict(return_value=Path("."))),
                ("write_heartbeat",{}),("collect",dict(return_value={})),("record_cycle",{}),
                ("deliver_notices",dict(side_effect=incident_error)),
                ("record_daily_report",{}),("deliver_periodic",dict(side_effect=periodic)),
                ("deliver_recovery_notices",dict(side_effect=recovery)),
            ):
                hooks[name]=stack.enter_context(patch.object(guardian,name,**kwargs))
            self.assertEqual(guardian.main(["--interval","30"]),0)
        self.assertEqual(hooks["record_cycle"].call_count,cycles)
        for pool in pools.values():pool.dispose.assert_called_once()
        return hooks,stop,periodic_inputs,recovery_inputs

    def test_same_local_conflict_keeps_other_lanes_and_cursors_progressing(self):
        conflict=guardian._NoticeConflict("notice_reconciliation_failed")
        h,stop,periodic,recovery=self._exercise(conflict,cycles=2)
        self.assertEqual(h["deliver_notices"].call_count,2)
        self.assertEqual(h["record_daily_report"].call_count,2)
        self.assertEqual(periodic,[{},{"reports":1}])
        self.assertEqual(recovery,[{},{"action":1}])
        self.assertEqual([c.kwargs["phase"] for c in h["write_heartbeat"].call_args_list],
                         ["sampling","journal_unavailable","sampling","journal_unavailable","stopped"])
        self.assertEqual(stop.wait.call_args_list,[call(60),call(120)])

    def test_global_outage_still_aborts_independent_lanes(self):
        h,stop,periodic,recovery=self._exercise(RuntimeError("shared synthetic outage"))
        h["record_daily_report"].assert_not_called()
        self.assertEqual((periodic,recovery),([],[]))
        self.assertEqual([c.kwargs["phase"] for c in h["write_heartbeat"].call_args_list],
                         ["sampling","journal_unavailable","stopped"])
        stop.wait.assert_called_once_with(60)

    def test_later_lane_outage_after_local_conflict_aborts_recovery(self):
        h,stop,periodic,recovery=self._exercise(guardian._NoticeConflict("notice_reconciliation_failed"),
                                               periodic_error=RuntimeError("shared synthetic outage"))
        h["record_daily_report"].assert_called_once()
        self.assertEqual((periodic,recovery),([{}],[]))
        self.assertEqual([c.kwargs["phase"] for c in h["write_heartbeat"].call_args_list],
                         ["sampling","journal_unavailable","stopped"])
        stop.wait.assert_called_once_with(60)
