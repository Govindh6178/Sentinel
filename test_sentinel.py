import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch as mock
from dulwich import porcelain
from app import app
from engine import investigate, review, patch

class Investigation(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.repo = porcelain.init(str(self.root))
        self.addCleanup(self.repo.close)
        self.commit("return 10 / (n or 1)")
        self.bad = self.commit("return 10 / n")
        self.commit("return 10 / n", "# Billing\n")
        self.log = '  File "/srv/bill.py", line 3, in price\nZeroDivisionError: division by zero'
        self.data = dict(root=str(self.root),log=self.log)
        app.config.update(TESTING=True,DATABASE=str(self.root/"test.sqlite"))
        self.client = app.test_client()
        self.opts = dict(base_url="http://127.0.0.1:8765",headers={"X-Sentinel":"1"})

    def commit(self, body, prefix=""):
        (self.root/"bill.py").write_bytes((prefix+"def price(n):\n    "+body+"\n").encode())
        self.repo.get_worktree().stage(["bill.py"])
        user = b"Test <test@example.org>"
        return self.repo.get_worktree().commit(message=b"change",author=user,committer=user).decode()

    def test_history(self):
        d,_ = investigate(**self.data)
        self.assertEqual(d["changes"][0]["commit"],self.bad)
        self.assertEqual(d["scanned"],2)

    def test_invalid(self):
        for log in ["",self.log.replace("bill","missing"),self.log.replace("3","99")]:
            with self.assertRaises(ValueError):
                investigate(self.root,log)

    def test_retry(self):
        d,s = investigate(**self.data)
        answer = dict(diagnosis="possible zero",test="price(0)",original="return 10 / n")
        with mock("engine.ask",side_effect=[("test",dict(tool="history",hypothesis="zero"),0),("test",dict(answer,replacement="return ("),0),("test",dict(answer,replacement="return 10 / (n or 1)"),0),("test",dict(decision="accept",reason="matches previous"),0)]):
            result = review(d,s,True)
        self.assertEqual(result["attempts"],2)
        self.assertIn("+    return 10 / (n or 1)",result["diff"])

    def test_wrong_line(self):
        d,s = investigate(**self.data)
        with self.assertRaises(ValueError):
            patch(d,s,dict(original="# Billing",replacement="# unrelated"))

    def test_dashboard(self):
        self.assertEqual(self.client.get("/",**self.opts).status_code,200)
        self.assertEqual(self.client.post("/cases",json=self.data).status_code,403)
        self.assertEqual(self.client.post("/cases",json=self.data,base_url=self.opts["base_url"]).status_code,403)

    def test_recurrence(self):
        def send(url,body):
            return self.client.post(url,json=body,**self.opts).status_code
        self.assertEqual(send("/cases",self.data),200)
        update = dict(version=1,state="Resolved")
        self.assertEqual(send("/cases/1",update),200)
        self.assertEqual(send("/cases",self.data),200)
        self.assertEqual(send("/cases/1",update),409)
        row = self.client.get("/cases",**self.opts).json[0]
        self.assertEqual((row["hits"],row["state"]),(2,"Open"))

    def test_real_exception(self):
        import traceback
        import runpy
        # Only run the fixed test fixture created by setUp, never user input.
        price = runpy.run_path(str(self.root/"bill.py"))["price"]
        try:
            price(0)
        except ZeroDivisionError:
            log = traceback.format_exc()
        else:
            self.fail("Expected the regression to trigger")
        result = self.client.post("/cases",json=dict(root=str(self.root),log=log),**self.opts)
        self.assertEqual(result.status_code,200)
        evidence = self.client.get("/cases",**self.opts).json[0]["evidence"]
        self.assertEqual(evidence["error"],"ZeroDivisionError")
        self.assertEqual(evidence["changes"][0]["commit"],self.bad)
