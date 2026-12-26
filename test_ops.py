import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from dulwich import porcelain
from ops import exceptions, propose, snapshot, isolated, github_slug, watch

TRACE = ['Traceback (most recent call last):','  File "calc.py", line 2, in price','ZeroDivisionError: zero']


class Operations(unittest.TestCase):
    def test_monitor(self):
        self.assertEqual(len(list(exceptions(TRACE+TRACE))),2)
        self.assertEqual(list(exceptions(TRACE[:2]+[None]+TRACE[2:])),[])

    def test_outbox(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"code"
            root.mkdir()
            with porcelain.init(str(root)) as repo:
                (root/"calc.py").write_bytes(b"def price(n):\n    return 10/n\n")
                repo.get_worktree().stage(["calc.py"])
                user=b"Test <test@example.org>"
                repo.get_worktree().commit(message=b"initial",author=user,committer=user)
            with patch("ops.follow",return_value=TRACE):
                watch(root,"log",Path(tmp)/"queue")
            self.assertEqual(len(list((Path(tmp)/"queue").glob("*.json"))),1)

    def test_github(self):
        api=Mock(side_effect=[{"default_branch":"main"},{"sha":"abc"},{"sha":"file"},{},{},{"html_url":"draft"}])
        self.assertEqual(propose("example/code","abc","calc.py",b"pass",api),"draft")
        self.assertTrue(api.call_args.args[2]["draft"])
        with self.assertRaises(ValueError):
            github_slug("example/../bad")
        api=Mock(side_effect=[{"default_branch":"main"},{"sha":"other"}])
        with self.assertRaises(ValueError):
            propose("example/code","abc","calc.py",b"pass",api)
        self.assertEqual(api.call_count,2)

    def test_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with porcelain.init(tmp) as repo:
                (root/"src").mkdir()
                (root/"src"/"calc.py").write_bytes(b"n = 0\n")
                repo.get_worktree().stage(["src/calc.py"])
                user=b"Test <test@example.org>"
                repo.get_worktree().commit(message=b"fixture",author=user,committer=user)
            delta=root/"fix.patch"
            delta.write_bytes(b"--- a/src/calc.py\n+++ b/src/calc.py\n@@ -1 +1 @@\n-n = 0\n+n = 1\n")
            def apply_edit(cmd, cwd, **kwargs):
                (Path(cwd)/"src"/"calc.py").write_bytes(b"n = 1\n")
            with patch("ops.subprocess.run",side_effect=apply_edit):
                _,_,files=snapshot(root,delta)
            self.assertEqual(files,{"src/calc.py":b"n = 1\n"})
            self.assertEqual((root/"src"/"calc.py").read_bytes(),b"n = 0\n")

    @unittest.skipUnless(os.getenv("SENTINEL_CONTAINER_TEST")=="1","requires Git and Docker")
    def test_container(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with porcelain.init(tmp) as repo:
                (root/"calc.py").write_bytes(b"def add(x):\n    return x - 1\n")
                (root/"test_calc.py").write_bytes(b"import unittest,calc\nclass Test(unittest.TestCase):\n    def test_add(self): self.assertEqual(calc.add(2),3)\n")
                repo.get_worktree().stage(["calc.py","test_calc.py"])
                user=b"Test <test@example.org>"
                repo.get_worktree().commit(message=b"regression",author=user,committer=user)
            delta=root/"fix.patch"
            delta.write_bytes(b"--- a/calc.py\n+++ b/calc.py\n@@ -1,2 +1,2 @@\n def add(x):\n-    return x - 1\n+    return x + 1\n")
            _,name,files=snapshot(root,delta)
            self.assertNotIn("fix.patch",files)
            isolated(files)
            files[name]=(root/name).read_bytes()
            with self.assertRaises(subprocess.CalledProcessError):
                isolated(files)
