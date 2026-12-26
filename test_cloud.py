import re
import tempfile
import unittest
from pathlib import Path
from dulwich import porcelain
from cloud import app, init
from engine import investigate

class Workspace(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)
        app.config.update(TESTING=True,DATABASE=str(self.path/"workspace.sqlite"))
        init()
        self.client=app.test_client()
        self.register("one")
        result=self.post("/agents",name="Laptop")
        self.key=re.search(r'id="key">([^<]+)',result.text)[1]
        self.headers={"Authorization":"Bearer "+self.key}

    def call(self,path,**kwargs):
        return self.client.open(path,base_url="http://127.0.0.1:8765",**kwargs)

    def post(self,path,**fields):
        csrf=re.search('name="csrf" value="([^"]+)',self.call("/").text if path!="/register" else self.call(path).text)[1]
        return self.call(path,method="POST",data=dict(fields,csrf=csrf))

    def register(self,name):
        self.assertEqual(self.post("/register",email=name+"@example.org",password="fixture-only-123").status_code,302)

    def api(self,path="heartbeat",data=None):
        return self.call("/api/"+path,method="POST",headers=self.headers,json=data or {})

    def test_pair(self):
        self.assertTrue(self.api().json["connected"])
        self.assertIn("Online",self.call("/agents").text)
        self.post("/revoke/1")
        self.assertEqual(self.api().status_code,401)

    def test_isolation(self):
        with porcelain.init(str(self.path)) as repo:
            for code in ("return 10/(n or 1)","return 10/n"):
                (self.path/"cost.py").write_bytes(("def cost(n):\n    "+code+"\n").encode())
                repo.get_worktree().stage(["cost.py"])
                user=b"Test <test@example.org>"
                repo.get_worktree().commit(message=b"edit",author=user,committer=user)
        d,_=investigate(self.path,'File "cost.py", line 2, in cost\nZeroDivisionError: division by zero')
        payload=dict(evidence=d,analysis={})
        self.assertEqual(self.api("report",payload).json["id"],1)
        self.assertIn("return 10/(n or 1)",self.call("/incidents/1").text)
        self.post("/incidents/1",version=1)
        self.assertIn("Reopen",self.call("/incidents/1").text)
        self.api("report",payload)
        self.assertIn("Resolve incident",self.call("/incidents/1").text)
        self.assertIn("2 reports",self.call("/").text)
        owner=self.client
        self.client=app.test_client()
        self.register("two")
        self.assertNotIn("ZeroDivisionError",self.call("/incidents").text)
        self.assertEqual(self.call("/incidents/1").status_code,404)
        self.post("/revoke/1")
        self.post("/incidents/1",version=3)
        self.assertEqual(self.api().status_code,200)
        self.client=owner
        self.assertIn("Resolve incident",self.call("/incidents/1").text)

    def test_guards(self):
        self.assertEqual(self.call("/agents",method="POST").status_code,403)
        self.assertEqual(self.call("/api/report",method="POST").status_code,401)
        self.assertEqual(self.api("report",{"bad":True}).status_code,400)
        self.post("/logout")
        self.assertEqual(self.call("/incidents").location,"/login")

import os
from unittest.mock import patch
from maintenance import backup

class Reliability(unittest.TestCase):
    setUp=Workspace.setUp
    call=Workspace.call
    post=Workspace.post
    register=Workspace.register
    api=Workspace.api

    def sample(self,n=1):
        return dict(evidence=dict(error="Issue"+str(n),path="calc.py",line=1,head="abc",
            context="private excerpt",changes=[],fingerprint=str(n)),analysis={})

    def test_replay_and_audit(self):
        self.headers["Idempotency-Key"]="report-key-123"
        self.assertEqual(self.api("report",self.sample()).json["id"],1)
        self.assertTrue(self.api("report",self.sample()).json["duplicate"])
        activity=self.call("/activity").text
        self.assertEqual(activity.count("Report received"),1)
        self.assertNotIn("private excerpt",activity)
        self.assertNotIn(self.key,activity)

    def test_pagination(self):
        for n in range(26):
            self.assertEqual(self.api("report",self.sample(n)).status_code,200)
        page=self.call("/incidents").text
        self.assertIn("Next 25",page)
        self.assertNotIn("Issue0",page)
        self.assertIn("Issue0",self.call("/incidents?offset=25").text)
        self.assertIn("Issue0",self.call("/incidents?q=Issue0").text)
        self.assertIn("Issue0",self.call("/incidents/1").text)

    def test_registration_and_health(self):
        with patch.dict(os.environ,SENTINEL_SIGNUP="closed"):
            self.assertEqual(self.call("/register").status_code,403)
        self.assertEqual(self.call("/ready").status_code,200)

    def test_snapshot(self):
        target=self.path/"copy.sqlite"
        backup(app.config["DATABASE"],target)
        with self.assertRaises(FileExistsError):
            backup(app.config["DATABASE"],target)
        app.config["DATABASE"]=str(target)
        self.assertEqual(self.api().status_code,200)

    def test_limit(self):
        import sqlite3, time
        db=sqlite3.connect(app.config["DATABASE"])
        with db:
            db.executemany("INSERT INTO events(uid,incident,ts) VALUES(1,1,?)",[(int(time.time()),)]*120)
        db.close()
        self.assertEqual(self.api("report",self.sample()).status_code,429)
