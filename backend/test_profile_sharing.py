"""Offline migration contract; actual grant/revoke acceptance requires PostgreSQL."""
import io
import unittest
from alembic import command
from alembic.script import ScriptDirectory
from pg_migrate import config_for,HEADS


class ProfileSharingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        out=io.StringIO()
        command.upgrade(config_for("core",output=out),"head",sql=True)
        cls.sql=out.getvalue()
        cls.sharing=cls.sql[cls.sql.index("CREATE TABLE gb_private.profile_share_settings"):]

    def test_scope_and_default_deny(self):
        revisions=ScriptDirectory.from_config(config_for("core")).iterate_revisions(HEADS["core"],"base")
        self.assertIn("core_068",{r.revision for r in revisions})
        for table in ("profile_share_settings","profile_share_grants"):
            self.assertIn("ALTER TABLE gb_private."+table+" FORCE ROW LEVEL SECURITY",self.sharing)
            self.assertIn("GRANT SELECT ON gb_private."+table+" TO gb_core_runtime",self.sharing)
            self.assertNotIn("GRANT INSERT ON gb_private."+table,self.sharing)
        self.assertIn("enabled boolean NOT NULL DEFAULT false",self.sharing)
        self.assertIn("CHECK(owner_id<>recipient_id)",self.sharing)
        self.assertIn("WHERE revoked_at IS NULL",self.sharing)

    def test_grant_revoke_and_recipient_bound_permission_contract(self):
        for signature in ("profile_share_toggle(boolean)","profile_share_search(text)",
                          "profile_share_grant(uuid,uuid,text)","profile_share_revoke(uuid)",
                          "profile_share_allowed(uuid,text)"):
            self.assertIn("REVOKE ALL ON FUNCTION gb_private."+signature+" FROM PUBLIC",self.sharing)
            self.assertIn("GRANT EXECUTE ON FUNCTION gb_private."+signature+" TO gb_core_runtime",self.sharing)
        self.assertIn("WHERE owner_id=actor FOR UPDATE",self.sharing)
        self.assertIn("IF permitted IS DISTINCT FROM true",self.sharing)
        self.assertIn("WHERE owner_id=actor AND grant_id=id AND revoked_at IS NULL",self.sharing)
        self.assertIn("WHERE owner_id=actor AND revoked_at IS NULL",self.sharing)
        self.assertIn("g.recipient_id=nullif(current_setting('gb.user_id',true),'')::uuid",self.sharing)
        self.assertIn("g.category=kind AND g.revoked_at IS NULL",self.sharing)
        self.assertIn("AND s.enabled",self.sharing)
        self.assertIn("AND o.active",self.sharing)
        self.assertIn("AND r.active",self.sharing)
        self.assertIn("ORDER BY u.username LIMIT 20",self.sharing)
        self.assertNotIn("password_hash",self.sharing)
        self.assertNotIn("broker_credentials",self.sharing)
        self.assertNotIn("GRANT EXECUTE",self.sharing.split("TO gb_core_runtime")[0])
