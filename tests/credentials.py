"""Exercise the real Windows encryption API in isolated profiles."""
import os
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from electroagent.provider import Provider,dpapi,DEFAULT
from electroagent.state import State

@unittest.skipUnless(os.name=="nt","Windows DPAPI")
class CredentialTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)
        self.secret="fixture-credential-"+os.urandom(12).hex()
        self.p=Provider(State(self.folder))

    def test_restart_and_clear(self):
        public=self.p.configure({"key":self.secret})
        self.assertTrue(public["has_key"])
        self.assertNotIn(self.secret,str(public))
        for f in self.folder.rglob("*"):
            if f.is_file():
                self.assertNotIn(self.secret.encode(),f.read_bytes())
        again=Provider(State(self.folder))
        self.assertTrue(again.configure({"key":"","model":"test"})["has_key"])
        self.assertEqual(again._read(again.config()),self.secret)
        again.configure({"clear_key":True})
        self.assertFalse(Provider(State(self.folder)).public()["has_key"])

    def test_binding(self):
        p=self.p
        p.configure({"key":self.secret})
        original=p._path(p.config())
        other={"provider":"OpenAI 兼容","base_url":"https://example.invalid/v1"}
        self.assertFalse(p.configure(other)["has_key"])
        p._path(p.config()).write_bytes(original.read_bytes())
        self.assertTrue(p.public()["key_error"])
        self.assertFalse(p.public()["has_key"])
        p.configure({"key":"other-fixture"})
        self.assertTrue(p.configure({"base_url":other["base_url"]+"/"})["has_key"])
        self.assertTrue(p.configure(DEFAULT)["has_key"])
        self.assertEqual(p._read(p.config()),self.secret)
        p.configure({"clear_key":True})
        self.assertTrue(p.configure(other)["has_key"])

    def test_migration(self):
        old=self.folder/"provider.dpapi"
        old.write_bytes(dpapi(self.secret.encode(),True))
        p=Provider(State(self.folder))
        self.assertFalse(old.exists())
        self.assertEqual(p._read(p.config()),self.secret)
        p.configure({"clear_key":True})
        self.assertFalse(Provider(State(self.folder)).public()["has_key"])

    def test_invalid(self):
        self.p.configure({"key":self.secret})
        for value in ("two words","中文","a\x00b","x"*4097):
            with self.assertRaises(ValueError):
                self.p.configure({"key":value})
        self.assertEqual(self.p._read(self.p.config()),self.secret)

    def test_invalid_legacy(self):
        self.p.legacy.write_bytes(b"invalid")
        p=Provider(State(self.folder))
        self.assertTrue(p.public()["key_error"])
        self.assertTrue(p.legacy.exists())
        self.assertFalse(p.configure({"clear_key":True})["key_error"])
