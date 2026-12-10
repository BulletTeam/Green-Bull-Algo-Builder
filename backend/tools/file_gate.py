"""Fail-closed local Work Contract gate for EXECUTION_TREE.md.

Run from any directory: python backend/tools/file_gate.py --batch A01 --base <git SHA>.
Only the selected contract's paths may differ from the base. Local tests must
execute (no skips). External acceptance is deliberately NOT certified here.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
FIELDS = {"file", "items", "symbols_required", "behavior", "callers_required",
          "tests_required", "forbidden", "touch"}


class GateError(ValueError):
    """Contract invalid or evidence missing."""


def git(root, *args):
    p = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    if p.returncode:
        raise GateError(f"git {' '.join(args)} failed: {p.stderr.strip()}")
    return p.stdout


def path_for(root, name):
    if not isinstance(name, str) or not name or Path(name).is_absolute():
        raise GateError("invalid relative file path")
    path = root / name
    if path.resolve() != path.absolute() or not path.resolve().is_relative_to(root.resolve()):
        raise GateError(f"unsafe contract path: {name}")
    return path


def read_batches(root):
    body = (root / "EXECUTION_TREE.md").read_text(encoding="utf-8")
    blocks = re.findall(r"^```json work-contract\s*\n(.*?)^```\s*$", body, re.M | re.S)
    batches = {}
    for block in blocks:
        try:
            batch = json.loads(block)
        except json.JSONDecodeError as exc:
            raise GateError(f"invalid contract JSON: {exc}") from exc
        bid = batch.get("batch")
        contracts = batch.get("contracts")
        if not isinstance(bid, str) or bid in batches or not isinstance(contracts, list) or not 1 <= len(contracts) <= 10:
            raise GateError("each batch needs a unique id and 1–10 files")
        claimed = set()  # Unique within this batch; historical contracts remain auditable.
        for c in contracts:
            if set(c) != FIELDS or c["touch"] != "ONCE":
                raise GateError(f"incomplete contract: {c.get('file')}")
            name = c["file"]
            path_for(root, name)
            if name in claimed:
                raise GateError(f"file planned more than once: {name}")
            claimed.add(name)
            for key in FIELDS - {"file", "touch"}:
                val = c[key]
                if not isinstance(val, list) or not val:
                    raise GateError(f"{name}: empty {key}")
            if not 3 <= len(c["behavior"]) <= 8 or any(not isinstance(x, str) or not x.strip() for x in c["behavior"]):
                raise GateError(f"{name}: specify 3–8 behaviors")
            if any(not re.fullmatch(r"GB-\d{2}-\d{2}", x) for x in c["items"]):
                raise GateError(f"{name}: invalid feature ID")
        batches[bid] = batch
    if not batches:
        raise GateError("no machine-readable Work Contract blocks found")
    return batches


def changed_paths(root, base):
    git(root, "rev-parse", "--verify", f"{base}^{{commit}}")
    tracked = git(root, "diff", "--name-only", "-z", "--no-renames", base, "--").split("\0")
    untracked = git(root, "ls-files", "--others", "--exclude-standard", "-z").split("\0")
    return set(tracked + untracked) - {""}


def definitions(source):
    tree = ast.parse(source)
    result = {}
    def visit(nodes, prefix=""):
        for node in nodes:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                name = prefix + node.name
                result[name] = node
                visit(node.body, name + ".")
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    if isinstance(target, ast.Name):
                        result[prefix + target.id] = node
    visit(tree.body)
    return result


def has_symbol(path, source, symbol):
    # SQL/route/JS symbols explicitly marked literal are checked as exact text;
    # this is a structural assertion, not a substitute for runtime tests.
    if symbol.startswith("literal:"):
        value = symbol.removeprefix("literal:")
        return bool(value) and value in source
    if path.suffix == ".py":
        return symbol in definitions(source)
    return bool(re.search(r"(?<![\w$])" + re.escape(symbol) + r"(?![\w$])", source))


def stub_errors(path, source, forbidden):
    errors = []
    if path.suffix == ".py":
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                body = list(node.body)
                if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
                    body.pop(0)
                if not body or all(isinstance(x, ast.Pass) or (isinstance(x, ast.Expr) and isinstance(x.value, ast.Constant) and x.value.value is Ellipsis) for x in body):
                    errors.append(f"pass/ellipsis-only function: {node.name}")
    for pattern in forbidden:
        if not isinstance(pattern, str) or not pattern:
            raise GateError(f"{path}: invalid forbidden regex")
        if re.search(pattern, source, flags=re.M):
            errors.append(f"forbidden pattern matched: {pattern}")
    return errors


def caller_exists(root, spec):
    # file + exact enclosing symbol (Python), with an explicit required reference.
    if not isinstance(spec, dict) or set(spec) != {"file", "scope", "reference"}:
        raise GateError("caller needs file, scope, reference")
    path = path_for(root, spec["file"])
    if not path.is_file():
        return False
    source = path.read_text(encoding="utf-8")
    scope = spec["scope"]
    if scope != "module":
        if path.suffix != ".py":
            raise GateError("non-Python caller scope must be module")
        node = definitions(source).get(scope)
        if node is None:
            return False
        source = ast.get_source_segment(source, node) or ""
    reference = spec["reference"]
    return isinstance(reference, str) and bool(reference) and reference in source


def run_tests(root, tests):
    # Test contract syntax: backend/test_module.py::Class.test_method.
    # Each named test must exist and be a single callable unittest case.
    modules = {}
    for spec in sorted(set(tests)):
        if not isinstance(spec, str) or "::" not in spec:
            raise GateError(f"invalid test id: {spec}")
        file, name = spec.split("::", 1)
        path = path_for(root, file)
        if not path.is_file() or path.suffix != ".py" or not re.fullmatch(r"[A-Za-z_]\w*\.test\w+", name):
            raise GateError(f"invalid named unittest: {spec}")
        if name not in definitions(path.read_text(encoding="utf-8")):
            raise GateError(f"missing named test: {spec}")
        modules.setdefault(path.parent, set()).add(path.stem + "." + name)
    count = 0
    for directory, names in sorted(modules.items()):
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join([str(root / "backend"), str(root / "builder"), str(directory)])
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        try:
            p = subprocess.run([sys.executable, "-m", "unittest", "-v", *sorted(names)], cwd=directory,
                               env=env, capture_output=True, text=True, timeout=300)
        except subprocess.TimeoutExpired as exc:
            raise GateError("named test timeout") from exc
        output = p.stdout + p.stderr
        print(output, end="")
        ran = re.findall(r"^Ran (\d+) tests? in ", output, re.M)
        if p.returncode or ran != [str(len(names))] or not re.search(r"^OK\s*$", output, re.M):
            raise GateError("named tests failed, skipped, expected-failed, or were not executed")
        count += len(names)
    return count


def check(root, batch, base):
    planned = {c["file"] for c in batch["contracts"]}
    changes = changed_paths(root, base)
    if changes != planned:
        raise GateError(f"change set mismatch; unchanged={sorted(planned-changes)} unplanned={sorted(changes-planned)}")
    git(root, "diff", "--check", base, "--")
    tests = []
    errors = []
    for contract in batch["contracts"]:
        name = contract["file"]
        path = path_for(root, name)
        try:
            if not path.is_file():
                raise GateError("planned file missing; deletion needs an explicit deletion contract")
            source = path.read_text(encoding="utf-8")
            for symbol in contract["symbols_required"]:
                if not has_symbol(path, source, symbol):
                    errors.append(f"{name}: missing symbol {symbol}")
            errors.extend(f"{name}: {e}" for e in stub_errors(path, source, contract["forbidden"]))
            for caller in contract["callers_required"]:
                if not caller_exists(root, caller):
                    errors.append(f"{name}: missing caller {caller}")
            tests.extend(contract["tests_required"])
        except (OSError, SyntaxError, GateError) as exc:
            errors.append(f"{name}: {exc}")
    if errors:
        raise GateError("\n".join(errors))
    count = run_tests(root, tests)
    # Tests must not mutate tracked source or add extra paths.
    if changed_paths(root, base) != planned:
        raise GateError("tests changed the contract's path set")
    return count


class GateTests(unittest.TestCase):
    def test_symbol_and_stub(self):
        p = Path("sample.py")
        self.assertTrue(has_symbol(p, "class A:\n def f(self): return 1\n", "A.f"))
        self.assertFalse(has_symbol(p, "# A.f\n", "A.f"))
        self.assertTrue(stub_errors(p, "def f():\n pass\n", []))
        self.assertFalse(stub_errors(p, "def f():\n try: return 1\n except ValueError: pass\n", []))

    def test_change_set_and_path_safety(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            git(root, "init", "-q")
            (root / "a.py").write_text("x=1\n")
            git(root, "add", "a.py")
            git(root, "-c", "user.name=Gate", "-c", "user.email=gate@example.invalid", "commit", "-qm", "base")
            self.assertEqual(changed_paths(root, "HEAD"), set())
            (root / "a.py").write_text("x=2\n")
            (root / "b.py").write_text("x=3\n")
            self.assertEqual(changed_paths(root, "HEAD"), {"a.py", "b.py"})
            with self.assertRaises(GateError):
                path_for(root, "../outside")

    def test_historical_file_revisit_not_duplicate_in_batch(self):
        contract = dict(file="a.py", items=["GB-01-03"], symbols_required=["x"],
                        behavior=["a", "b", "c"], callers_required=[{"file":"a.py","scope":"module","reference":"x"}],
                        tests_required=["test_x.py::T.test_x"], forbidden=["placeholder"], touch="ONCE")
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            def save(batches):
                (root/"EXECUTION_TREE.md").write_text("\n".join("```json work-contract\n"+json.dumps(b)+"\n```" for b in batches))
            save([dict(batch="old",contracts=[contract]),dict(batch="new",contracts=[contract])])
            self.assertEqual(set(read_batches(root)),{"old","new"})
            save([dict(batch="new",contracts=[contract,contract])])
            with self.assertRaises(GateError):read_batches(root)

    def test_real_named_test_and_skip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "test_gate_fixture.py").write_text("import unittest\nclass T(unittest.TestCase):\n def test_ok(self): self.assertEqual(1,1)\n @unittest.skip('no evidence')\n def test_skip(self): self.fail()\n")
            self.assertEqual(run_tests(root, ["test_gate_fixture.py::T.test_ok"]), 1)
            with self.assertRaises(GateError):
                run_tests(root, ["test_gate_fixture.py::T.test_skip"])
            with self.assertRaises(GateError):
                run_tests(root, ["test_gate_fixture.py::T.test_missing"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch")
    parser.add_argument("--base")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return 0 if unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(GateTests)).wasSuccessful() else 1
    if not args.batch or not args.base:
        parser.error("--batch and --base required")
    try:
        batches = read_batches(ROOT)
        if args.batch not in batches:
            raise GateError("unknown batch")
        batch = batches[args.batch]
        count = check(ROOT, batch, args.base)
    except (GateError, OSError, ValueError) as exc:
        print(f"FILE GATE FAIL: {exc}", file=sys.stderr)
        return 1
    print(f"FILE GATE PASS (local only): {args.batch}; {len(batch['contracts'])} files; {count} named tests")
    print("External CI and owner evidence remain separate acceptance gates.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
