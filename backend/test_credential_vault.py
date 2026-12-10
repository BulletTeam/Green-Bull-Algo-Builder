import json
import os
import tempfile
import unittest
from pathlib import Path
from credential_vault import LocalVault,seal,unseal,create_private,read_private

class VaultTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.dir=Path(self.tmp.name)/"vault"
    def tearDown(self):self.tmp.cleanup()
    def test_roundtrip_and_nonce(self):
        key=os.urandom(32)
        a=seal(key,"one",{"token":"fixture"})
        b=seal(key,"one",{"token":"fixture"})
        self.assertNotEqual(a,b)
        self.assertNotIn(b"fixture",a)
        self.assertEqual(unseal(key,"one",a),{"token":"fixture"})
    def test_tamper_scope_wrong_key(self):
        key=os.urandom(32);a=seal(key,"one",{"value":3})
        for k,scope in ((os.urandom(32),"one"),(key,"two")):
            with self.assertRaises(ValueError):unseal(k,scope,a)
        obj=json.loads(a)
        c=obj["ciphertext"];obj["ciphertext"]=("A" if c[0]!="A" else "B")+c[1:]
        with self.assertRaises(ValueError):unseal(key,"one",json.dumps(obj).encode())
    def test_version_and_size(self):
        key=os.urandom(32);obj=json.loads(seal(key,"one",{}));obj["v"]=2
        with self.assertRaises(ValueError):unseal(key,"one",json.dumps(obj).encode())
        with self.assertRaises(ValueError):seal(key,"one",{"v":float("nan")})
    def test_persistence_and_no_overwrite(self):
        v=LocalVault(self.dir,True);v.save_new({"test":"secret"})
        self.assertEqual(LocalVault(self.dir).load(),{"test":"secret"})
        self.assertEqual(v.key_path.stat().st_mode&0o777,0o600)
        self.assertEqual(v.data_path.stat().st_mode&0o777,0o600)
        with self.assertRaises(FileExistsError):v.save_new({"test":"replacement"})
        self.assertEqual(v.load(),{"test":"secret"})
    def test_permissions_and_symlink(self):
        v=LocalVault(self.dir,True);v.save_new({})
        v.key_path.chmod(0o644)
        with self.assertRaises(PermissionError):LocalVault(self.dir)
        v.key_path.chmod(0o600)
        link=self.dir/"link";link.symlink_to(v.key_path)
        with self.assertRaises(OSError):read_private(link)
        self.dir.chmod(0o755)
        with self.assertRaises(PermissionError):LocalVault(self.dir)
    def test_missing_key_not_regenerated(self):
        v=LocalVault(self.dir,True);v.save_new({})
        v.key_path.unlink()
        with self.assertRaises(ValueError):LocalVault(self.dir,True)
        self.assertFalse(v.key_path.exists())

    def test_concurrent_creation_without_hardlinks(self):
        from concurrent.futures import ThreadPoolExecutor
        from unittest.mock import patch
        with patch.object(os, "link", side_effect=AssertionError("hardlink unavailable"), create=True):
            with ThreadPoolExecutor(8) as pool:
                vaults=list(pool.map(lambda _: LocalVault(self.dir,True),range(24)))
            self.assertEqual(len({v._key for v in vaults}),1)
            def save(i):
                try:
                    vaults[i].save_new({"winner":i})
                    return i
                except FileExistsError:
                    return None
            with ThreadPoolExecutor(8) as pool:
                winners=[i for i in pool.map(save,range(24)) if i is not None]
            self.assertEqual(len(winners),1)
            self.assertEqual(LocalVault(self.dir).load(),{"winner":winners[0]})
            target=self.dir/"missing"
            link=self.dir/"dangling"
            link.symlink_to(target)
            with self.assertRaises(FileExistsError):create_private(link,b"fixture")
            self.assertTrue(link.is_symlink())
            self.assertFalse(target.exists())


    def test_duplicate_envelope_field_and_control_scope_rejected(self):
        key=os.urandom(32)
        blob=seal(key,"scope",{"value":1})
        duplicate=blob.replace(b'{"v":1,',b'{"v":1,"v":1,',1)
        with self.assertRaises(ValueError):unseal(key,"scope",duplicate)
        with self.assertRaises(ValueError):seal(key,"scope\nother",{})

    def test_backup_verification_is_readonly_and_requires_original_key(self):
        vault=LocalVault(self.dir,True);vault.save_new({"fixture":"private"})
        backup=self.dir.parent/"backup";backup.mkdir(mode=0o700)
        create_private(backup/"master.key",read_private(vault.key_path))
        create_private(backup/"runtime.aes",read_private(vault.data_path))
        before={p:p.read_bytes() for p in (vault.key_path,vault.data_path,backup/"master.key",backup/"runtime.aes")}
        self.assertTrue(vault.verify_backup(backup))
        self.assertEqual({p:p.read_bytes() for p in before},before)
        (backup/"runtime.aes").write_bytes(seal(vault._key,"postgres-runtime",{"fixture":"different"}))
        with self.assertRaisesRegex(ValueError,"Backup contents differ"):vault.verify_backup(backup)
        (backup/"master.key").write_bytes(os.urandom(32))
        with self.assertRaisesRegex(ValueError,"Backup key mismatch"):vault.verify_backup(backup)
        self.assertEqual(vault.load(),{"fixture":"private"})

if __name__=="__main__":unittest.main()
