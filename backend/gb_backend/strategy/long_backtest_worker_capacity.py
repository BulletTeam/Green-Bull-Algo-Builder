"""Fail-closed resource admission for a single isolated historical worker.

An actual completed, approved disposable PG cold profile is required. A
synthetic fixture can measure resources, never certify market coverage.
No default budget, no production probe or process is started on import.
"""
from dataclasses import asdict,dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil


def _hash(v):
    return type(v) is str and len(v)==64 and all(c in "0123456789abcdef" for c in v)


def _canonical(v):
    return json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8")


def _positive(v):
    return type(v) is int and v>0


@dataclass(frozen=True,slots=True)
class ColdProfile:
    engine_sha256:str
    policy_sha256:str
    profile_version:int
    actual_disposable_pg:bool
    completed:bool
    single_engine_evaluation:bool
    fixture_kind:str
    calendar_days:int
    option_rows:int
    series:int
    max_series_rows:int
    source_payload_bytes:int
    typed_payload_bytes:int
    model_frames:int
    model_payload_bytes:int
    report_archive_bytes:int  # raw canonical chart map, not packed quota
    report_packed_bytes:int
    peak_rss_bytes:int
    local_disk_growth_bytes:int
    core_disk_growth_bytes:int
    wall_millis:int
    cpu_millis:int

    def digest(self):
        return sha256(_canonical(asdict(self))).hexdigest()


@dataclass(frozen=True,slots=True)
class CapacityLimits:
    # Explicit approved upper operational limits, not model/codec caps.
    approved_profile_sha256:str
    rss_bytes:int
    local_growth_bytes:int
    core_growth_bytes:int
    wall_millis:int
    cpu_millis:int
    reserve_ram_bytes:int
    reserve_local_bytes:int
    reserve_core_bytes:int
    worker_cpu_milli:int
    reserve_cpu_milli:int


@dataclass(frozen=True,slots=True)
class CapacitySample:
    available_ram_bytes:int
    local_free_bytes:int
    core_free_bytes:int
    same_filesystem:bool
    cpu_capacity_milli:int
    load_milli:int


def admit(profile,limits,sample,policy,engine_sha256):
    """Pure comparison: only exact completed measured envelope may admit."""
    if (type(profile) is not ColdProfile or type(limits) is not CapacityLimits
            or type(sample) is not CapacitySample or not _hash(engine_sha256)
            or not _hash(limits.approved_profile_sha256)):
        raise ValueError("approved completed cold capacity profile required")
    from .backtest_long_saved_policy import LongSavedBacktestPolicy
    if type(policy) is not LongSavedBacktestPolicy:
        raise ValueError("exact long historical policy required")
    if policy.wide_chart_fixture_profile is not None:
        # The wide codec measurement profile allows disposable tests only.
        # It cannot be promoted into a runtime policy by a matching hash.
        raise ValueError("disposable wide chart fixture cannot admit a worker")
    policy_hash=sha256(_canonical(policy.receipt())).hexdigest()
    if (profile.profile_version!=1 or profile.actual_disposable_pg is not True
            or profile.completed is not True or profile.single_engine_evaluation is not True
            or profile.fixture_kind not in ("synthetic","retained_fixture")
            or profile.engine_sha256!=engine_sha256 or profile.policy_sha256!=policy_hash
            or profile.digest()!=limits.approved_profile_sha256):
        raise ValueError("cold capacity profile identity or completion mismatch")
    measured=(profile.calendar_days,profile.option_rows,profile.series,profile.max_series_rows,
        profile.source_payload_bytes,profile.typed_payload_bytes,profile.model_frames,
        profile.model_payload_bytes,profile.report_archive_bytes,profile.report_packed_bytes,profile.peak_rss_bytes,
        profile.wall_millis,profile.cpu_millis)
    if (any(not _positive(v) for v in measured)
            or type(profile.local_disk_growth_bytes) is not int or profile.local_disk_growth_bytes<0
            or not _positive(profile.core_disk_growth_bytes)
            or profile.calendar_days<policy.input.calendar_days
            or profile.option_rows<policy.input.max_raw_option_rows
            or profile.series<policy.input.max_series
            or profile.max_series_rows<policy.input.max_series_rows
            or profile.source_payload_bytes>policy.input.max_source_payload_bytes
            or profile.typed_payload_bytes>policy.input.max_typed_payload_bytes
            or profile.model_frames>policy.max_model_frames
            or profile.model_payload_bytes>policy.max_model_payload_bytes
            or profile.report_archive_bytes>policy.max_archive_bytes):
        # The actual completed benchmark has to cover the admitted requested
        # row/series/day envelope. Policy payload ceilings are separate upper
        # operational bounds and cannot be represented as measured bytes.
        raise ValueError("cold capacity profile does not cover admitted input")
    ceilings=(limits.rss_bytes,limits.local_growth_bytes,limits.core_growth_bytes,limits.wall_millis,
        limits.cpu_millis,limits.reserve_ram_bytes,limits.reserve_local_bytes,limits.reserve_core_bytes,
        limits.worker_cpu_milli,limits.reserve_cpu_milli)
    if (any(not _positive(v) for v in ceilings)
            or limits.rss_bytes<profile.peak_rss_bytes
            or limits.local_growth_bytes<profile.local_disk_growth_bytes
            or limits.core_growth_bytes<profile.core_disk_growth_bytes
            or limits.wall_millis<profile.wall_millis
            or limits.cpu_millis<profile.cpu_millis
            or limits.worker_cpu_milli*profile.wall_millis<1000*profile.cpu_millis):
        raise ValueError("approved worker limits below measured cold envelope")
    check_headroom(sample,limits)
    return limits.approved_profile_sha256


def check_headroom(sample,limits):
    if (type(sample) is not CapacitySample or type(sample.same_filesystem) is not bool
            or any(not _positive(v) for v in (sample.available_ram_bytes,sample.local_free_bytes,
                sample.core_free_bytes,sample.cpu_capacity_milli))
            or type(sample.load_milli) is not int or sample.load_milli<0):
        raise ValueError("live local capacity evidence unavailable")
    local=limits.local_growth_bytes+limits.reserve_local_bytes
    core=limits.core_growth_bytes+limits.reserve_core_bytes
    disk_ok=(min(sample.local_free_bytes,sample.core_free_bytes)>=local+core if sample.same_filesystem
             else sample.local_free_bytes>=local and sample.core_free_bytes>=core)
    if (sample.available_ram_bytes<limits.rss_bytes+limits.reserve_ram_bytes
            or not disk_ok or sample.cpu_capacity_milli-sample.load_milli<
            limits.worker_cpu_milli+limits.reserve_cpu_milli):
        raise ValueError("local cold Backtest capacity unavailable")


def _unified_group(cgroup_text):
    """Only a complete unified hierarchy, not a hybrid or truncated group."""
    entries=[line.split(":",2) for line in cgroup_text.splitlines()]
    if len(entries)!=1 or len(entries[0])!=3 or entries[0][:2]!=["0",""]:
        raise ValueError("unverified unified cgroup")
    group=entries[0][2]
    path=Path(group)
    if not path.is_absolute() or group.startswith("//") or str(path)!=group or ".." in path.parts:
        raise ValueError("unverified cgroup path")
    return group


def _full_cgroup2_mount(base,mountinfo):
    """Require the kernel's full cgroup2 mount, never a shadowed subtree."""
    exact=[]
    cgroup2_count=0
    for row in mountinfo.splitlines():
        left,sep,right=row.partition(" - ")
        parts,fs=left.split(),right.split()
        if not sep or len(parts)<6 or len(fs)<3:
            raise ValueError("unverified mount topology")
        mountpoint=parts[4]
        if fs[0]=="cgroup2":
            cgroup2_count+=1
        if mountpoint==str(base):
            exact.append((parts[3],fs[0]))
        elif mountpoint.startswith(str(base)+"/"):
            raise ValueError("hidden cgroup ancestor controls")
    if exact!=[("/","cgroup2")] or cgroup2_count!=1:
        raise ValueError("full cgroup2 hierarchy unavailable")


def _group_path(base,group):
    path=base/group.lstrip("/")
    resolved=path.resolve(strict=True)
    if resolved!=path or not resolved.is_dir() or (resolved!=base and base not in resolved.parents):
        raise ValueError("unverified cgroup path")
    return resolved


def _optional_control(path):
    # Only actual ENOENT can identify a kernel-root exception. An unreadable
    # file, invalid value, symlink or any partial control set still refuses.
    try:
        if path.is_symlink():
            raise ValueError("unverified cgroup control file")
        return path.read_text().strip()
    except FileNotFoundError:
        return None


def _control(path):
    value=_optional_control(path)
    if value is None:
        raise FileNotFoundError(2,"missing cgroup control",str(path))
    return value


def _uint(value):
    if not value or not value.isascii() or not value.isdecimal():
        raise ValueError("invalid cgroup resource value")
    return int(value)


def _apply_controls(values,available,cpu):
    mem,used,quota_text=values
    used=_uint(used)
    if mem!="max":
        available=min(available,max(0,_uint(mem)-used))
    quota,period=quota_text.split()
    period=_uint(period)
    if period==0:
        raise ValueError("invalid cgroup CPU period")
    if quota!="max":
        quota=_uint(quota)
        if quota==0:
            raise ValueError("invalid cgroup CPU quota")
        cpu=min(cpu,quota*1000//period)
    return available,cpu


def _root_cpuset_contains(value,affinity):
    ranges=[]
    for chunk in value.split(","):
        fields=chunk.split("-")
        if len(fields) not in (1,2):
            raise ValueError("invalid root effective cpuset")
        start=_uint(fields[0])
        end=_uint(fields[-1])
        if start>end:
            raise ValueError("invalid root effective cpuset")
        ranges.append((start,end))
    if not affinity or not all(any(lo<=v<=hi for lo,hi in ranges) for v in affinity):
        raise ValueError("kernel affinity disagrees with root effective cpuset")


def _cgroup_headroom(base,mountinfo,self_cgroup,pid1_cgroup,*,pid,available,affinity):
    """Read verified actual hierarchy; private injectable inputs for unit tests.

    Kernel cgroup-v2 documentation: cgroup.type, memory.max/current and
    cpu.max are non-root interface files. The full kernel root (not a
    namespace/delegation root) normally has none. Honor a complete published
    root limit set if a kernel supplies one; never infer limits from a
    partially missing or inaccessible controller.
    https://docs.kernel.org/admin-guide/cgroup-v2.html
    """
    base=Path(base)
    if not base.is_absolute() or base.resolve(strict=True)!=base or not base.is_dir():
        raise ValueError("unverified cgroup mountpoint")
    _full_cgroup2_mount(base,mountinfo)
    group=_unified_group(self_cgroup)
    init_group=_unified_group(pid1_cgroup)
    current=_group_path(base,group)
    init=_group_path(base,init_group)
    # Corroborate that both this process and visible PID 1 are actually
    # members in the resolved hierarchy rather than a fabricated path.
    if str(pid) not in _control(current/"cgroup.procs").split() or "1" not in _control(init/"cgroup.procs").split():
        raise ValueError("unverified cgroup process membership")
    # A namespace-mounted non-root cgroup can also appear as '/'. Its type
    # file or a subtree mount identifies it; hidden ancestors are not safe
    # capacity evidence, even when its local limits are readable.
    if _optional_control(base/"cgroup.type") is not None:
        raise ValueError("hidden non-root cgroup hierarchy")
    required={"cpu","memory"}
    if (not required.issubset(set(_control(base/"cgroup.controllers").split()))
            or not required.issubset(set(_control(base/"cgroup.subtree_control").split()))):
        raise ValueError("unverified root resource controllers")
    stats=dict(line.split(maxsplit=1) for line in _control(base/"cpu.stat").splitlines())
    _uint(stats["usage_usec"])
    _root_cpuset_contains(_control(base/"cpuset.cpus.effective"),affinity)

    cpu=len(affinity)*1000
    # Every finite ancestor limit binds this process. The genuine hierarchy
    # root is the only location where these controls may all be absent.
    for leaf in (current,*current.parents):
        if leaf==base:
            root_values=tuple(_optional_control(leaf/name) for name in ("memory.max","memory.current","cpu.max"))
            if all(v is None for v in root_values):
                break
            if any(v is None for v in root_values):
                raise ValueError("partial root resource limits")
            available,cpu=_apply_controls(root_values,available,cpu)
            break
        if base not in leaf.parents or _control(leaf/"cgroup.type")!="domain":
            raise ValueError("unverified non-root cgroup topology")
        values=tuple(_control(leaf/name) for name in ("memory.max","memory.current","cpu.max"))
        available,cpu=_apply_controls(values,available,cpu)
    return available,cpu


def probe_linux(local_path,core_path):
    """Read-only Linux/cgroup-v2 headroom probe for explicitly local storage.

    A remote PG storage path is not interchangeable with local disk. Caller
    must supply verified physical paths and separately check DB quotas.
    Unrecognized host/cgroup evidence fails closed.
    """
    try:
        local=Path(local_path).resolve(strict=True)
        core=Path(core_path).resolve(strict=True)
        if not local.is_dir() or not core.is_dir():
            raise ValueError()
        mem={}
        for line in Path("/proc/meminfo").read_text().splitlines():
            key,value=line.split(":",1)
            parts=value.split()
            if len(parts)==2 and parts[1]=="kB":
                mem[key]=_uint(parts[0])*1024
        affinity=os.sched_getaffinity(0)
        available,cpu=_cgroup_headroom(Path("/sys/fs/cgroup"),Path("/proc/self/mountinfo").read_text(),
            Path("/proc/self/cgroup").read_text(),Path("/proc/1/cgroup").read_text(),
            pid=os.getpid(),available=mem["MemAvailable"],affinity=affinity)
        return CapacitySample(available,shutil.disk_usage(local).free,shutil.disk_usage(core).free,
            local.stat().st_dev==core.stat().st_dev,cpu,int(os.getloadavg()[0]*1000))
    except (OSError,ValueError,KeyError,StopIteration,AttributeError,ZeroDivisionError) as exc:
        raise ValueError("verified local Linux capacity probe unavailable") from exc


def check_running_capacity(initial,sample,limits,rss_bytes,cpu_millis,wall_millis):
    """Remaining reserved headroom; never confuse child RSS with free RAM."""
    if (type(initial) is not CapacitySample or type(sample) is not CapacitySample
            or sample.same_filesystem!=initial.same_filesystem
            or any(type(v) is not int or v<0 for v in (rss_bytes,cpu_millis,wall_millis))):
        raise ValueError("running historical capacity evidence unavailable")
    if rss_bytes>limits.rss_bytes or cpu_millis>limits.cpu_millis or wall_millis>limits.wall_millis:
        raise ValueError("historical worker resource ceiling reached")
    if sample.same_filesystem:
        growth=max(0,min(initial.local_free_bytes,initial.core_free_bytes)
                    -min(sample.local_free_bytes,sample.core_free_bytes))
        remaining=limits.local_growth_bytes+limits.core_growth_bytes-growth
        disk_ok=(remaining>=0 and min(sample.local_free_bytes,sample.core_free_bytes)>=
                 remaining+limits.reserve_local_bytes+limits.reserve_core_bytes)
    else:
        local=limits.local_growth_bytes-max(0,initial.local_free_bytes-sample.local_free_bytes)
        core=limits.core_growth_bytes-max(0,initial.core_free_bytes-sample.core_free_bytes)
        disk_ok=(local>=0 and core>=0 and sample.local_free_bytes>=local+limits.reserve_local_bytes
                 and sample.core_free_bytes>=core+limits.reserve_core_bytes)
    if (not disk_ok or sample.available_ram_bytes<limits.reserve_ram_bytes+max(0,limits.rss_bytes-rss_bytes)
            or sample.cpu_capacity_milli<limits.worker_cpu_milli+limits.reserve_cpu_milli
            or sample.cpu_capacity_milli-sample.load_milli<limits.reserve_cpu_milli):
        raise ValueError("remaining historical worker headroom unavailable")
