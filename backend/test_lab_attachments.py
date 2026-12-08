"""Offline attachment request validation; actual persistence is exercised in pg_market_ci."""
import base64
import hashlib
import unittest
import uuid
from desk_auth import Denied
from gb_backend.database import lab_attachments as a


class AttachmentTests(unittest.TestCase):
    def setUp(self):
        self.raw=b"research note\n"
        self.body=dict(project_id=None,lab_id=str(uuid.uuid4()),panel_id=str(uuid.uuid4()),
                       revision=1,attachment_id=str(uuid.uuid4()),filename="note.txt",
                       content_type="text/plain",data=base64.b64encode(self.raw).decode())

    def test_exact_content_and_scope(self):
        result=a.validate_upload(self.body)
        self.assertEqual(result["content"],self.raw)
        self.assertEqual(result["sha256"],hashlib.sha256(self.raw).hexdigest())
        self.assertEqual(result["size_bytes"],len(self.raw))
        self.assertEqual(result["layout_revision"],1)
        self.assertIsNone(result["project_id"])

    def test_reject_unbounded_or_untrusted_request(self):
        for changes in (dict(filename="../note.txt"),dict(filename="x"+chr(92)+"note.txt"),
                        dict(filename="a\x00.txt"),dict(filename="a.exe"),dict(content_type="text/html"),
                        dict(data="$$"),dict(data=""),dict(data="YQ"),dict(revision=True),
                        dict(revision=0),dict(project_id="not-an-id"),dict(owner_id=str(uuid.uuid4())),
                        dict(data=base64.b64encode(b"x"*(a.MAX_BYTES+1)).decode()),
                        dict(data=base64.b64encode(b"\xff").decode())):
            with self.subTest(changes=list(changes)):
                with self.assertRaises((ValueError,TypeError)):
                    a.validate_upload(dict(self.body,**changes))

    def test_opaque_type_signature_and_size_boundary(self):
        for kind,name,raw in (("application/pdf","sample.pdf",b"%PDF-1.7\n"),
                              ("image/png","sample.png",b"\x89PNG\r\n\x1a\n"),
                              ("image/jpeg","sample.jpg",b"\xff\xd8\xff"),
                              ("text/plain","sample.txt",b"x"*a.MAX_BYTES)):
            with self.subTest(kind=kind):
                result=a.validate_upload(dict(self.body,content_type=kind,filename=name,
                                  data=base64.b64encode(raw).decode()))
                self.assertEqual(result["size_bytes"],len(raw))
        with self.assertRaisesRegex(ValueError,"signature"):
            a.validate_upload(dict(self.body,content_type="application/pdf",filename="a.pdf"))

    def test_only_saved_notes_panel_is_valid_parent(self):
        lab=uuid.UUID(self.body["lab_id"]);panel=uuid.UUID(self.body["panel_id"])
        layout=dict(labs=[dict(id=str(lab),panels=[dict(id=str(panel),tool="notes")])])
        a.require_notebook(layout,lab,panel)
        layout["labs"][0]["panels"][0]["tool"]="sheet"
        with self.assertRaises(Denied):a.require_notebook(layout,lab,panel)
        with self.assertRaises(Denied):a.require_notebook(dict(labs=[]),lab,panel)


    def test_metadata_never_contains_content_or_owner(self):
        from datetime import datetime,timezone
        data=a.validate_upload(self.body)
        row=dict(data,owner_id=uuid.uuid4(),created_at=datetime.now(timezone.utc))
        self.assertEqual(a.verified_content(row),self.raw)
        receipt=a.public(row)
        self.assertNotIn("content",receipt)
        self.assertNotIn("owner_id",receipt)
        self.assertEqual(receipt["sha256"],hashlib.sha256(self.raw).hexdigest())
        for patch in (dict(content=b"corrupt"),dict(size_bytes=0),dict(sha256="0"*64)):
            with self.subTest(patch=patch),self.assertRaises(RuntimeError):
                a.verified_content(dict(row,**patch))


if __name__=="__main__":
    unittest.main()
