"""Reproducible local evaluation. Uses temporary Git repositories and never executes model output."""
import argparse
import ast
import json
from pathlib import Path
import tempfile
from dulwich import porcelain
from engine import investigate, review

CASES=[
    ("average","ZeroDivisionError","return sum(items) / len(items) if items else 0","return sum(items) / len(items)"),
    ("first","IndexError","return items[0] if items else None","return items[0]"),
    ("display","KeyError","return items.get('name', 'Guest')","return items['name']"),
    ("uppercase","AttributeError","return (items or '').upper()","return items.upper()"),
    ("count","TypeError","return len(items or [])","return len(items)"),
]


def trial(name,error,good,bad,local=True):
    with tempfile.TemporaryDirectory() as folder:
        file=Path(folder)/"example.py"
        user=b"Evaluation <benchmark@example.org>"
        with porcelain.init(folder) as repo:
            commits=[]
            for prefix,statement in [("",good),("",bad),("# Service module\n",bad)]:
                text=prefix+"def "+name+"(items):\n    "+statement+"\n"
                file.write_bytes(text.encode())
                repo.get_worktree().stage(["example.py"])
                commits.append(repo.get_worktree().commit(message=b"update",author=user,committer=user).decode())
        data,src=investigate(folder,f'File "example.py", line 3, in {name}\n{error}: fixture')
        result=review(data,src,local)
        # Strict structural comparison, not semantic or behavioral correctness.
        additions=[s[1:] for s in result["diff"].splitlines() if s.startswith("+") and not s.startswith("+++")]
        match=False
        if len(additions)==1:
            try:
                match=ast.dump(ast.parse(additions[0].strip()))==ast.dump(ast.parse(good))
            except SyntaxError:
                pass
        return dict(case=name,attributed=data["changes"][0]["commit"]==commits[1],model=result["model"],
                    seconds=result["seconds"],calls=result["calls"],verdict=result["verdict"],
                    matches_reference=match,steps=result["steps"],diagnosis=result["diagnosis"],
                    reason=result["reason"],diff=result["diff"],test=result["test"])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gemini",action="store_true",help="Send only synthetic examples to Gemini")
    parser.add_argument("--out",default="evaluation.json")
    args=parser.parse_args()
    rows=[]
    for case in CASES:
        result=trial(*case,local=not args.gemini)
        rows.append(result)
        print(result["case"],result["verdict"],result["matches_reference"],result["seconds"],flush=True)
        Path(args.out).write_text(json.dumps(rows,indent=2),encoding="utf8")
