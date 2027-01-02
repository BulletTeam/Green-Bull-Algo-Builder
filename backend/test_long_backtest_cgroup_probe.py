"""Pure fake sysfs regression for the verified hierarchy parser.

These temporary-directory fixtures exercise every fail-closed branch only;
they are never actual capacity samples or admission evidence.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from gb_backend.strategy import long_backtest_worker_capacity as capacity


class CgroupHierarchyTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name)/"cgroup"
        self.base.mkdir()
        self.parent=self.base/"system.slice"
        self.parent.mkdir()
        self.current=self.parent/"worker.service"
        self.current.mkdir()
        self.init=self.base/"init.scope"
        self.init.mkdir()
        self.mountinfo=f"10 1 0:42 / {self.base} rw,nosuid,nodev,noexec - cgroup2 cgroup rw\n"
        self.self_cgroup="0::/system.slice/worker.service\n"
        self.pid1_cgroup="0::/init.scope\n"
        self.put(self.base,"cgroup.controllers","cpuset cpu memory pids")
        self.put(self.base,"cgroup.subtree_control","cpuset cpu memory pids")
        self.put(self.base,"cpu.stat","usage_usec 100\nuser_usec 90\nsystem_usec 10")
        self.put(self.base,"cpuset.cpus.effective","0-3")
        for leaf in (self.parent,self.current,self.init):
            self.put(leaf,"cgroup.type","domain")
            self.put(leaf,"memory.max","max")
            self.put(leaf,"memory.current","100")
            self.put(leaf,"cpu.max","max 100000")
        self.put(self.current,"cgroup.procs","42\n55")
        self.put(self.init,"cgroup.procs","1")

    def put(self,leaf,name,value):
        (leaf/name).write_text(value+"\n")

    def read(self,**kwargs):
        values=dict(base=self.base,mountinfo=self.mountinfo,
                    self_cgroup=self.self_cgroup,pid1_cgroup=self.pid1_cgroup,
                    pid=42,available=8192,affinity={0,1,2,3})
        values.update(kwargs)
        return capacity._cgroup_headroom(**values)

    def test_kernel_root_only_exemption_preserves_child_and_ancestor_limits(self):
        self.put(self.parent,"memory.max","4096")
        self.put(self.parent,"memory.current","512")
        self.put(self.parent,"cpu.max","200000 100000")
        self.put(self.current,"memory.max","2048")
        self.put(self.current,"memory.current","200")
        self.put(self.current,"cpu.max","150000 100000")
        self.assertEqual(self.read(),(1848,1500))
        # Tighter host available RAM and effective affinity remain limiting.
        self.assertEqual(self.read(available=1024,affinity={0}),(1024,1000))

    def test_self_at_verified_full_root_is_supported(self):
        self.put(self.base,"cgroup.procs","42")
        self.assertEqual(self.read(self_cgroup="0::/\n"),(8192,4000))

    def test_complete_root_control_values_if_present_are_honored(self):
        self.put(self.base,"memory.max","2048")
        self.put(self.base,"memory.current","512")
        self.put(self.base,"cpu.max","75000 100000")
        self.assertEqual(self.read(),(1536,750))
        # Never treat partially present root controls as unlimited.
        (self.base/"memory.current").unlink()
        with self.assertRaisesRegex(ValueError,"partial root"):
            self.read()

    def test_missing_nonroot_control_is_never_ignored(self):
        for leaf,name in ((self.current,"memory.max"),(self.current,"memory.current"),
                          (self.parent,"cpu.max"),(self.parent,"cgroup.type")):
            path=leaf/name
            old=path.read_text()
            path.unlink()
            try:
                with self.subTest(leaf=leaf.name,name=name),self.assertRaises((OSError,ValueError)):
                    self.read()
            finally:path.write_text(old)

    def test_hidden_or_unknown_hierarchy_is_refused(self):
        for mount in ("",self.mountinfo.replace("0:42 / ","0:42 /delegated "),
                      self.mountinfo.replace("cgroup2 cgroup","tmpfs tmpfs"),
                      self.mountinfo+self.mountinfo,
                      self.mountinfo+f"11 10 0:43 / {self.parent} rw - tmpfs tmpfs rw\n"):
            with self.subTest(mount=mount),self.assertRaises(ValueError):
                self.read(mountinfo=mount)
        # A delegated namespace root has a cgroup.type even if pathname '/'
        # appears in mountinfo; do not treat its potentially hidden parent
        # constraints as unlimited.
        self.put(self.base,"cgroup.type","domain")
        self.put(self.base,"memory.max","4096")
        self.put(self.base,"memory.current","100")
        self.put(self.base,"cpu.max","100000 100000")
        with self.assertRaisesRegex(ValueError,"hidden"):
            self.read()

    def test_unknown_group_and_unverified_membership_refused(self):
        for group in ("0::/missing\n","0::/system.slice/../init.scope\n","0:://system.slice/worker.service\n",
                      "1:cpu:/hidden\n0::/system.slice/worker.service\n"):
            with self.subTest(group=group),self.assertRaises((OSError,ValueError)):
                self.read(self_cgroup=group)
        (self.base/"alias").symlink_to(self.parent,target_is_directory=True)
        with self.assertRaises(ValueError):
            self.read(self_cgroup="0::/alias/worker.service\n")
        with self.assertRaises(ValueError):self.read(pid=77)
        self.put(self.init,"cgroup.procs","3")
        with self.assertRaisesRegex(ValueError,"membership"):self.read()

    def test_root_topology_and_controller_evidence_required(self):
        for name,bad in (("cgroup.controllers","cpuset pids"),
                         ("cgroup.subtree_control","cpuset cpu"),
                         ("cpuset.cpus.effective","4-7"),
                         ("cpu.stat","user_usec 0")):
            path=self.base/name
            old=path.read_text()
            self.put(self.base,name,bad)
            try:
                with self.subTest(name=name),self.assertRaises((ValueError,KeyError)):
                    self.read()
            finally:path.write_text(old)
        self.put(self.parent,"cgroup.type","threaded")
        with self.assertRaisesRegex(ValueError,"non-root"):self.read()

    def test_control_parse_fail_closed_and_unbounded_values(self):
        self.assertEqual(self.read(),(8192,4000))
        self.put(self.current,"memory.max","-1")
        with self.assertRaises(ValueError):self.read()
        self.put(self.current,"memory.max","max")
        self.put(self.current,"cpu.max","max 0")
        with self.assertRaises(ValueError):self.read()
        self.put(self.current,"cpu.max","1 100000")
        # Exact fractional quota conservatively floors to 0 milliCPU; the
        # existing capacity sample/admission rejects unavailable headroom.
        self.assertEqual(self.read(),(8192,0))


if __name__=="__main__":
    unittest.main()
