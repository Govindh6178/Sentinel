import unittest
from unittest.mock import patch
from engine import review

class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.src=["def first(items):\n","    return items[0]\n"]
        self.frame=dict(error="IndexError",path="x.py",line=2,function="first",context="".join(self.src),
                        changes=[dict(before="return items[0] if items else None",after="return items[0]")])
        self.plan=dict(tool="history",hypothesis="Unprotected indexing")
        self.edit=dict(diagnosis="No empty check",test="first([])",original="return items[0]",
                       replacement="return items[0] if items else None")

    def simulate(self,*responses):
        with patch("engine.ask",side_effect=[("fixture",r,1) for r in responses]) as model:
            result=review(self.frame,self.src,True)
        self.assertEqual(result["calls"],model.call_count)
        return result

    def test_reconsider(self):
        result=self.simulate(self.plan,dict(self.edit,replacement="return None"),
            dict(decision="revise",reason="Preserve nonempty behavior"),self.edit,
            dict(decision="accept",reason="Consistent with prior contract"))
        self.assertEqual(result["calls"],5)
        self.assertIn("if items",result["diff"])

    def test_critic_blocks(self):
        result=self.simulate(self.plan,self.edit,dict(decision="abstain",reason="Need contract"))
        self.assertEqual(result["diff"],"")
        self.assertEqual(result["verdict"],"abstain")

    def test_unknown_tool(self):
        with self.assertRaises(ValueError):
            self.simulate(dict(self.plan,tool="execute"))

    def test_abstain(self):
        self.frame["changes"]=[]
        result=self.simulate(self.plan,dict(self.edit,original="",replacement=""))
        self.assertIn("read context",result["steps"])
        self.assertEqual(result["calls"],2)
        self.assertFalse(result["diff"])

    def test_invalid_edits_exhaust_budget(self):
        broken=dict(self.edit,replacement="return (")
        result=self.simulate(self.plan,broken,broken)
        self.assertFalse(result["diff"])
        self.assertEqual(result["calls"],3)

    def test_ast_equivalent_original(self):
        result=self.simulate(self.plan,dict(self.edit,original="return items[ 0 ]"),
            dict(decision="accept",reason="Restores the previous guard"))
        self.assertIn("matches prior syntax",result["steps"])
        self.assertIn("if items",result["diff"])

    def test_no_history_shortcut(self):
        result=self.simulate(self.plan,self.edit,dict(decision="abstain",reason="Unknown contract"))
        self.assertIn("matches prior syntax",result["steps"])
        self.assertEqual(result["diff"],"")

    def test_unrelated_original(self):
        invalid=dict(self.edit,original="return items[1]")
        result=self.simulate(self.plan,invalid,invalid)
        self.assertFalse(result["diff"])
