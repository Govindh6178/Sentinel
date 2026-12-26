"""Multi-account Sentinel service. No Git or model access in the service."""
import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from flask import Flask, request, session, g, abort, redirect, render_template, Response, flash
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__, static_folder="assets")
origin = os.getenv("SENTINEL_ORIGIN","http://127.0.0.1:8765").rstrip("/")
secret = os.getenv("SENTINEL_SECRET")
if origin != "http://127.0.0.1:8765" and (not origin.startswith("https://") or len(secret or "")<32):
    raise RuntimeError("Configure an HTTPS origin and persistent SENTINEL_SECRET (32+ characters)")
app.config.update(SECRET_KEY=secret or secrets.token_hex(), MAX_CONTENT_LENGTH=256000,
    SESSION_COOKIE_SECURE=origin.startswith("https:"),SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_NAME="sentinel_cloud",PERMANENT_SESSION_LIFETIME=86400,
    DATABASE=os.getenv("SENTINEL_DB",str(Path(__file__).with_name("workspace.sqlite"))))

def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()

def init():
    db=sqlite3.connect(app.config["DATABASE"])
    db.executescript("""
    PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE,password TEXT);
    CREATE TABLE IF NOT EXISTS agents(id INTEGER PRIMARY KEY,uid INTEGER,name TEXT,keyhash TEXT UNIQUE,seen INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS incidents(id INTEGER PRIMARY KEY,uid INTEGER,aid INTEGER,fp TEXT,
      hits INTEGER DEFAULT 1,seen INTEGER,closed INTEGER DEFAULT 0,payload TEXT,version INTEGER DEFAULT 1, UNIQUE(aid,fp));
    CREATE INDEX IF NOT EXISTS timeline ON incidents(uid,seen);
    CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,uid INTEGER,incident INTEGER,ts INTEGER);
    CREATE INDEX IF NOT EXISTS history ON events(uid,ts);
    CREATE TABLE IF NOT EXISTS failures(email TEXT,ts INTEGER);
    """)
    db.close()

@app.before_request
def setup():
    if request.host != origin.split("//")[1]:
        abort(403)
    g.db=sqlite3.connect(app.config["DATABASE"],timeout=10)
    g.db.row_factory=sqlite3.Row
    g.now=int(time.time())
    if request.endpoint in ("static","receive","health"):
        return
    if request.method=="POST" and (not session.get("csrf") or request.form.get("csrf")!=session["csrf"]):
        abort(403)
    session.setdefault("csrf",secrets.token_urlsafe())
    g.uid=session.get("uid")
    if not g.uid and request.endpoint!="auth":
        return redirect("/login")

@app.teardown_request
def close(exc):
    if "db" in g:
        g.db.close()

@app.after_request
def headers(r):
    r.headers.update({"Cache-Control":"no-store","Content-Security-Policy":"default-src 'self'; style-src 'self' 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'","X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer"})
    return r

@app.get("/health")
def health():
    return {"ok":bool(g.db.execute("SELECT 1 FROM users LIMIT 0").description)}

@app.route("/login",methods=["GET","POST"])
@app.route("/register",methods=["GET","POST"])
def auth():
    signup=request.path=="/register"
    if request.method=="POST":
        email=request.form.get("email","").strip().lower()
        pw=request.form.get("password","")
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",email) or len(email)>254 or not 12<=len(pw)<=200:
            flash("Enter an email and a password of 12–200 characters.")
        elif g.db.execute("SELECT count(*) FROM failures WHERE email=? AND ts>?",(email,g.now-300)).fetchone()[0]>=8:
            flash("Too many attempts. Try again in five minutes.")
        else:
            row=g.db.execute("SELECT * FROM users WHERE email=?",(email,)).fetchone()
            uid=None
            if signup and not row:
                try:
                    with g.db:
                        uid=g.db.execute("INSERT INTO users(email,password) VALUES(?,?)",(email,generate_password_hash(pw))).lastrowid
                except sqlite3.IntegrityError:
                    pass
            elif not signup and row and check_password_hash(row["password"],pw):
                uid=row["id"]
            if uid:
                session.clear()
                session.permanent=True
                session.update(uid=uid,email=email)
                return redirect("/")
            with g.db:
                g.db.execute("DELETE FROM failures WHERE ts<?",(g.now-300,))
                g.db.execute("INSERT INTO failures VALUES(?,?)",(email,g.now))
            flash("Account unavailable. Try signing in." if signup else "Check your email and password.")
    return render_template("workspace.html",auth=True,signup=signup)

@app.post("/logout")
def logout():
    session.clear()
    return redirect("/login")

@app.template_filter()
def stamp(ts):
    return datetime.fromtimestamp(ts,timezone.utc).strftime("%d %b · %H:%M")

def workspace(page="Overview",ident=None,key=None):
    agents=g.db.execute("SELECT id,name,seen FROM agents WHERE uid=? ORDER BY id DESC",(g.uid,)).fetchall()
    rows=g.db.execute("""SELECT i.*, a.name FROM incidents i JOIN agents a ON a.id=i.aid
        WHERE i.uid=? ORDER BY i.seen DESC,i.id DESC""",(g.uid,)).fetchall()
    items=[dict(dict(r),**json.loads(r["payload"])) for r in rows]
    current=None
    if ident:
        current=next((r for r in items if r["id"]==ident),None)
        if not current:
            abort(404)
    days=[(g.now//86400-i)*86400 for i in range(13,-1,-1)]
    counts=dict(g.db.execute("SELECT ts/86400*86400,count(*) FROM events WHERE uid=? AND ts>=? GROUP BY 1",(g.uid,days[0])))
    series=[(stamp(t)[:6],counts.get(t,0)) for t in days]
    return render_template("workspace.html",page=page,items=items,agents=agents,now=g.now,
        current=current,key=key,origin=origin,series=series,peak=max([1,*counts.values()]),
        total=sum(counts.values()),online=sum(a["seen"]>g.now-65 for a in agents))

@app.get("/")
def home():
    return workspace()

@app.get("/incidents")
def incidents():
    return workspace("Incidents")

@app.get("/incidents/<int:ident>")
def detail(ident):
    return workspace("Incidents",ident)

@app.post("/incidents/<int:ident>")
def toggle(ident):
    with g.db:
        if not g.db.execute("UPDATE incidents SET closed=1-closed,version=version+1 WHERE id=? AND uid=? AND version=?",
                            (ident,g.uid,request.form.get("version"))).rowcount:
            flash("Incident changed. Review the latest evidence.")
    return redirect(f"/incidents/{ident}")

@app.get("/patch/<int:ident>/<int:version>")
def download(ident,version):
    row=g.db.execute("SELECT payload FROM incidents WHERE uid=? AND id=? AND version=?",(g.uid,ident,version)).fetchone()
    diff=row and json.loads(row[0])["analysis"].get("diff")
    if not diff:
        abort(404)
    return Response(diff,mimetype="text/plain",headers={"Content-Disposition":f"attachment; filename=incident-{ident}.patch"})

@app.route("/agents",methods=["GET","POST"])
def agents():
    key=None
    if request.method=="POST":
        name=request.form.get("name","").strip()
        if not 1<=len(name)<=60:
            abort(400)
        key=secrets.token_urlsafe(32)
        with g.db:
            g.db.execute("INSERT INTO agents(uid,name,keyhash) VALUES(?,?,?)",(g.uid,name,digest(key)))
    return workspace("Agents",key=key)

@app.post("/revoke/<int:ident>")
def revoke(ident):
    with g.db:
        g.db.execute("UPDATE agents SET keyhash=NULL,seen=-1 WHERE id=? AND uid=?",(ident,g.uid))
    return redirect("/agents")

@app.post("/api/<action>")
def receive(action):
    if action not in ("heartbeat","report"):
        abort(404)
    token=request.headers.get("Authorization","")
    if not token.startswith("Bearer "):
        abort(401)
    with g.db:
        agent=g.db.execute("UPDATE agents SET seen=? WHERE keyhash=? RETURNING id,uid",(g.now,digest(token[7:]))).fetchone()
        if not agent:
            abort(401)
        if action=="heartbeat":
            return {"connected":True}
        p=request.json
        try:
            d,a=p["evidence"],p["analysis"]
            if not isinstance(a,dict) or not all(isinstance(d[k],str) for k in ("fingerprint","error","path","head","context")):
                abort(400)
            if not isinstance(d["line"],int) or not isinstance(d["changes"],list) or not all(isinstance(c,dict) and isinstance(c.get("commit"),str) for c in d["changes"]):
                abort(400)
            if not isinstance(a.get("diff",""),str):
                abort(400)
        except (KeyError,TypeError):
            abort(400)
        ident=g.db.execute("""INSERT INTO incidents(uid,aid,fp,seen,payload) VALUES(?,?,?,?,?)
          ON CONFLICT(aid,fp) DO UPDATE SET hits=hits+1, closed=0, version=version+1,
          seen=excluded.seen,payload=excluded.payload RETURNING id""",
          (agent["uid"],agent["id"],d["fingerprint"],g.now,json.dumps(dict(evidence=d,analysis=a)))).fetchone()[0]
        g.db.execute("INSERT INTO events(uid,incident,ts) VALUES(?,?,?)",(agent["uid"],ident,g.now))
    return {"id":ident}

if __name__=="__main__":
    from waitress import serve
    init()
    serve(app,host=os.getenv("BIND","127.0.0.1"),port=8765,max_request_body_size=256000)
