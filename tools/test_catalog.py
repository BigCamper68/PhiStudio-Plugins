import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import catalog


class CatalogTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.index = self.root / "index.json"
        self.modules = self.root / "modules"
        self.index.write_text('{"format":1,"plugins":[]}')
        self.manifest = dict(id="author.tool", version="1.0.0",
                             backend={"kind": "wasm", "entry": "plugin.wasm"})
        self.module = b"example"
        self.enterContext(patch.multiple(catalog, INDEX=self.index, MODULES=self.modules,
                                         fetch=self.fetch))
        self.enterContext(patch.object(catalog.subprocess, "run"))

    def fetch(self, base, name, limit):
        return {"manifest.json": json.dumps(self.manifest).encode(),
                "README.md": b"# Instructions", "plugin.wasm": self.module}[name]

    def act(self, command, repo="author/repo", **kwargs):
        args = ["catalog.py", command, "--id", self.manifest["id"],
                "--repository", repo, "--revision", "a" * 40]
        with patch("sys.argv", args + [f"--{k}={v}" for k, v in kwargs.items()]):
            catalog.main()

    def test_lifecycle_and_shared_modules(self):
        self.act("publish", "https://github.com/author/repo")
        self.assertEqual(json.loads(self.index.read_text())["plugins"][0]["readme"], "# Instructions")
        self.manifest["id"] = "author.next"
        self.act("publish")
        self.act("remove")
        self.assertEqual(len(list(self.modules.iterdir())), 1)
        self.manifest.update(id="author.tool", version="1.1.0")
        self.module = b"new"
        self.act("update")
        self.assertEqual([p.read_bytes() for p in self.modules.iterdir()], [b"new"])
        self.act("remove")
        self.assertEqual(list(self.modules.iterdir()), [])

    def test_failed_checks_preserve_listing(self):
        self.act("publish")
        before = self.index.read_bytes()
        for operation, repo in [("publish", "author/repo"), ("update", "other/repo")]:
            with self.assertRaises(SystemExit):
                self.act(operation, repo)
        self.module = b"changed"
        for version in ["1.0.0", "1.0.0+build", "1.0.0-rc.1", "0.9.9"]:
            self.manifest["version"] = version
            with self.assertRaises(SystemExit):
                self.act("update")
        self.assertEqual(self.index.read_bytes(), before)
        next(self.modules.iterdir()).write_bytes(b"corrupt")
        with self.assertRaisesRegex(SystemExit, "digest mismatch"):
            self.act("check")

    def test_invalid_inputs(self):
        for field in [dict(directory="../bad"), dict(revision="main"), dict(mirror="../bad")]:
            with self.assertRaises(SystemExit):
                self.act("publish", **field)
        self.manifest["backend"]["kind"] = "native"
        with self.assertRaises(SystemExit):
            self.act("publish")
        self.assertLess(catalog.precedence("1.0.0-rc.2"), catalog.precedence("1.0.0-rc.10"))

    def test_hide_update_restore_keeps_identity_and_bytes(self):
        self.act("publish")
        original = self.index.read_bytes()
        files = list(self.modules.iterdir())
        self.act("hide")
        self.assertEqual(json.loads(self.index.read_text())["plugins"], [])
        self.assertEqual(files, list(self.modules.iterdir()))
        self.assertEqual(files[0].read_bytes(), self.module)
        for command in ["publish", "hide"]:
            with self.assertRaises(SystemExit):
                self.act(command)
        self.act("restore")
        self.assertEqual(original, self.index.read_bytes())
        self.act("hide")
        self.module = b"updated"
        self.manifest["version"] = "1.1.0"
        self.act("update")
        self.assertEqual(json.loads(self.index.read_text())["plugins"], [])
        self.act("restore")
        self.assertEqual(json.loads(self.index.read_text())["plugins"][0]["manifest"], self.manifest)
        with self.assertRaises(SystemExit):
            self.act("restore")

    def test_official_ids_and_hidden_module_references(self):
        self.manifest["id"] = "studio.hands"
        with self.assertRaisesRegex(SystemExit, "Reserved"):
            self.act("publish")
        with patch.object(catalog, "studio_package", return_value=(self.manifest, "Analysis", self.module)):
            self.act("publish", catalog.EDITOR_REPO)
        self.assertEqual(len(json.loads(self.index.read_text())["official"]), 1)
        self.act("hide")
        self.manifest["id"] = "author.tool"
        self.act("publish")
        self.act("remove")
        self.assertEqual(len(list(self.modules.iterdir())), 1)
        self.manifest["id"] = "studio.hands"
        self.act("restore")
        self.assertEqual(len(json.loads(self.index.read_text())["official"]), 1)
