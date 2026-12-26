"""Sentinel command-line companion. Run python ops.py --help."""
import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tarfile
import tempfile
import time
import urllib.request

from dulwich import porcelain
from dulwich.repo import Repo
from engine import ERROR, investigate

IMAGE = "python:3.12-slim"


def github_slug(name):
    if not re.fullmatch(r"[\w-]+/[\w.-]+", name, re.ASCII) or name.endswith(("/.", "/..")):
        raise ValueError("Use a GitHub owner/repository name")
    return name


def clone(name, destination):
    url = "https://github.com/" + github_slug(name) + ".git"
    if Path(destination).exists():
        raise ValueError("Choose a new folder")
    with porcelain.clone(url, str(destination)) as repo:
        print("Checked out", repo.head().decode())


def follow(path, interval=1):
    """Follow appended lines, including replacement and truncation."""
    path = Path(path)
    identity, cursor, partial = None, 0, ""
    first = True
    while True:
        try:
            with path.open("rb") as stream:
                stat = os.fstat(stream.fileno())
                if first:
                    cursor = stat.st_size
                    first = False
                elif identity != stat.st_ino or stat.st_size < cursor:
                    cursor, partial = 0, ""
                    yield None
                identity = stat.st_ino
                stream.seek(cursor)
                chunk = stream.read(65536)
                cursor = stream.tell()
        except FileNotFoundError:
            first = False
            time.sleep(interval)
            continue
        if not chunk:
            time.sleep(interval)
            continue
        parts = (partial + chunk.decode("utf8", "replace")).split("\n")
        partial = parts.pop()[-64000:]
        yield from parts


def exceptions(lines):
    buffer = ""
    for line in lines:
        if line is None:
            buffer = ""
        elif "Traceback (most recent call last):" in line:
            buffer = "Traceback (most recent call last):\n"
        elif buffer:
            buffer += line + "\n"
            if len(buffer) > 128000:
                buffer = ""
            elif ERROR.match(line.rstrip()):
                yield buffer
                buffer = ""


def watch(root, logfile, outbox):
    dest = Path(outbox).resolve()
    if dest.is_relative_to(Path(root).resolve()) or dest.is_relative_to(Path(__file__).resolve().parent):
        raise ValueError("Keep reports outside the checkout and Sentinel folder")
    dest.mkdir(mode=0o700, parents=True, exist_ok=True)
    print("Listening for new Python tracebacks. Ctrl+C to stop.", flush=True)
    for trace in exceptions(follow(logfile)):
        try:
            evidence, _ = investigate(root, trace)
        except (KeyError, ValueError, OSError) as error:
            print("Skipped", type(error).__name__, flush=True)
            continue
        path = dest / f"{time.time_ns()}.json"
        path.write_text(json.dumps(dict(evidence=evidence, analysis={}), indent=2), encoding="utf8")
        print(evidence["error"], "->", path, flush=True)


def snapshot(root, patch):
    """Assemble a disposable tree from regular tracked files, with no .git or untracked files."""
    raw = Path(patch).read_bytes()
    if len(raw) > 64000:
        raise ValueError("Patch too large")
    match = re.match(rb"--- a/([\w./ -]+\.py)\r?\n\+\+\+ b/\1\r?\n@@ ", raw)
    if not match or raw.count(b"\n+++ ") != 1 or b"\ndiff --git " in raw:
        raise ValueError("Expected a single Sentinel Python patch")
    name = match[1].decode()
    files = {}
    size = 0
    with Repo(str(root)) as repo:
        head = repo.head()
        def traverse(tree, prefix=""):
            nonlocal size
            for entry in tree.items():
                part = entry.path.decode()
                if part in (".", "..") or part.lower()==".git" or any(c in part for c in "/\\:"):
                    raise ValueError("Unsupported path")
                key = prefix + part
                if entry.mode == 0o040000:
                    traverse(repo[entry.sha], key + "/")
                elif entry.mode in (0o100644, 0o100755):
                    blob = repo[entry.sha]
                    size += blob.raw_length()
                    if size > 32000000 or len(files) >= 4000:
                        raise ValueError("Repository exceeds the isolated test limit")
                    files[key] = blob.data
        traverse(repo[repo[head].tree])
    if name not in files:
        raise ValueError("Patch target missing from HEAD")
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(files[name])
        subprocess.run(["git","apply","--whitespace=nowarn","-"], cwd=tmp, input=raw, check=True, timeout=15)
        edited = target.read_bytes()
        if target.is_symlink() or edited == files[name]:
            raise ValueError("Invalid edit")
        compile(edited, name, "exec")
        files[name] = edited
    return head.decode(), name, files


def isolated(files):
    """No host mounts, provider keys or network inside the test container."""
    data = io.BytesIO()
    with tarfile.open(mode="w", fileobj=data) as tar:
        for path, content in files.items():
            info = tarfile.TarInfo(path)
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
    label = "sentinel-" + secrets.token_hex(8)
    script = """import subprocess, sys, tarfile
with tarfile.open(fileobj=sys.stdin.buffer, mode='r|') as bundle:
    bundle.extractall('/work', filter='data')
cmd = ['python','-B','-m','unittest','discover','-v']
proc = subprocess.Popen(cmd, cwd='/work', stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
count = 0
for line in proc.stdout:
    if line.startswith(b'Ran ') and b' test' in line:
        count = int(line.split()[1])
    print(line.decode(errors='replace').rstrip(), flush=True)
sys.exit(proc.wait() or (0 if count else 2))
"""
    cmd = ["docker","run","--rm","-i","--name",label,"--network=none","--read-only",
           "--cap-drop=ALL","--security-opt=no-new-privileges","--pids-limit=64","--memory=512m",
           "--cpus=1","--user=65534:65534","--tmpfs=/work:rw,nosuid,nodev,size=80m,mode=1777",
           "--tmpfs=/tmp:rw,nosuid,nodev,size=32m,mode=1777",IMAGE,"python","-I","-c",script]
    try:
        subprocess.run(cmd, input=data.getvalue(), timeout=120, check=True)
    finally:
        subprocess.run(["docker","rm","-f",label],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10)


def request_repo(slug, endpoint, body=None, method=None):
    token = os.environ["GH_TOKEN"]
    req = urllib.request.Request("https://api.github.com/repos/"+github_slug(slug)+endpoint,
        json.dumps(body).encode() if body else None,
        headers={"Authorization":"Bearer "+token,"Content-Type":"application/json",
                 "Accept":"application/vnd.github+json"},method=method)
    with urllib.request.urlopen(req, timeout=25) as response:
        return json.load(response)


def propose(slug, head, path, content, api=request_repo):
    from urllib.parse import quote
    base = api(slug,"")["default_branch"]
    if api(slug,"/commits/"+quote(base,safe=""))["sha"] != head:
        raise ValueError("Local HEAD must match the remote default branch")
    endpoint = "/contents/"+quote(path)
    sha = api(slug,endpoint+"?ref="+head)["sha"]
    branch = "sentinel/review-" + secrets.token_hex(6)
    api(slug,"/git/refs",dict(ref="refs/heads/"+branch,sha=head))
    print("Created branch",branch)
    api(slug,endpoint,dict(branch=branch,sha=sha,message="Review proposed change to "+path,
        content=base64.b64encode(content).decode()),"PUT")
    result = api(slug,"/pulls",dict(title="Review Sentinel change to "+path,head=branch,base=base,
        draft=True,body="Patched snapshot passed isolated unittest discovery. Review behavior before merging."))
    return result["html_url"]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="command",required=True)
    for name, fields in {"clone":"slug destination","watch":"repo logfile outbox",
                         "verify":"repo patch","pr":"repo patch slug","send":"report url"}.items():
        cmd=sub.add_parser(name)
        for field in fields.split():
            cmd.add_argument(field)
    args=parser.parse_args()
    if args.command=="clone":
        clone(args.slug,args.destination)
    elif args.command=="watch":
        watch(args.repo,args.logfile,args.outbox)
    elif args.command=="send":
        from agent import send
        payload=json.loads(Path(args.report).read_text(encoding="utf8"))
        print(json.dumps(payload,indent=2))
        if input(f"Send this report to {args.url}? Type SEND: ")=="SEND":
            print(send(args.url,os.environ["SENTINEL_AGENT_KEY"],"report",payload))
    else:
        head,path,files=snapshot(args.repo,args.patch)
        print("Testing",head,path,hashlib.sha256(files[path]).hexdigest())
        isolated(files)
        if args.command=="pr":
            from difflib import unified_diff
            with Repo(str(args.repo)) as repo:
                old=repo[repo[head.encode()].tree.lookup_path(repo.__getitem__,path.encode())[1]].data
            print("".join(unified_diff(old.decode().splitlines(True),files[path].decode().splitlines(True))))
            if input("Type "+args.slug+" to publish this draft PR: ")==args.slug:
                print(propose(args.slug,head,path,files[path]))


if __name__=="__main__":
    main()
