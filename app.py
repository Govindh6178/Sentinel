from contextlib import closing
import json
import os
import sqlite3
import time
from pathlib import Path
from flask import Flask, request, render_template, jsonify, abort, Response
from waitress import serve
from engine import investigate, review

app = Flask(__name__,static_folder=None)
app.config.update(MAX_CONTENT_LENGTH=256000, DATABASE=os.getenv("SENTINEL_DB",str(Path(__file__).with_name("cases.sqlite"))))

def db():
    con = sqlite3.connect(app.config["DATABASE"],timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS cases(
        id INTEGER PRIMARY KEY, fingerprint TEXT UNIQUE, hits INTEGER, state TEXT,
        seen TEXT, evidence TEXT, analysis TEXT, version INTEGER)""")
    return con

@app.before_request
def guard():
    if request.host != "127.0.0.1:8765" or request.headers.get("Sec-Fetch-Site") == "cross-site":
        abort(403)
    if request.method == "POST" and (not request.is_json or request.headers.get("X-Sentinel")!="1"):
        abort(403)

@app.after_request
def secure(response):
    response.headers["Cache-Control"]="no-store"
    response.headers["Content-Security-Policy"]="default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"
    return response

@app.get("/")
def home():
    return render_template("index.html")

@app.get("/cases")
def listing():
    with closing(db()) as con, con:
        rows = con.execute("SELECT * FROM cases ORDER BY seen DESC,id DESC LIMIT 100")
        return jsonify([dict(dict(r),evidence=json.loads(r["evidence"]),analysis=json.loads(r["analysis"])) for r in rows])

@app.post("/cases")
def ingest():
    data = request.json
    try:
        if not Path(data["root"]).is_absolute():
            raise ValueError("Enter the absolute repository folder.")
        evidence, src = investigate(data["root"],data["log"])
    except ValueError as exc:
        return jsonify(error=str(exc)),400
    except Exception:
        return jsonify(error="Cannot read repository. Check the folder, HEAD and file encoding."),400
    analysis = {}
    if data.get("provider") in ("gemini","ollama"):
        try:
            start = time.monotonic()
            analysis = review(evidence,src,data["provider"]=="ollama")
            analysis["seconds"]=round(time.monotonic()-start,2)
        except Exception as exc:
            analysis={"error":f"AI review unavailable ({type(exc).__name__}). Check model configuration and connectivity."}
    with closing(db()) as con, con:
        row = con.execute("""INSERT INTO cases VALUES(NULL,?,1,'Open',strftime('%Y-%m-%d %H:%M:%f','now'),?,?,1)
            ON CONFLICT(fingerprint) DO UPDATE SET hits=hits+1, state='Open', seen=excluded.seen,
            evidence=excluded.evidence, analysis=excluded.analysis, version=version+1 RETURNING id""",
            (evidence["fingerprint"],json.dumps(evidence),json.dumps(analysis))).fetchone()
    return jsonify(id=row[0])

@app.post("/cases/<int:ident>")
def update(ident):
    state = request.json.get("state")
    if state not in ("Resolved","Open"):
        abort(400)
    with closing(db()) as con, con:
        if not con.execute("UPDATE cases SET state=?,version=version+1 WHERE id=? AND version=?",
                           (state,ident,request.json.get("version"))).rowcount:
            return jsonify(error="Incident changed. Refresh and try again."),409
    return jsonify(id=ident)

@app.get("/cases/<int:ident>/<int:version>/patch")
def download(ident,version):
    with closing(db()) as con, con:
        row = con.execute("SELECT analysis FROM cases WHERE id=? AND version=?",(ident,version)).fetchone()
    diff = row and json.loads(row[0]).get("diff")
    if not diff:
        abort(404)
    return Response(diff,mimetype="text/plain",headers={"Content-Disposition":f"attachment; filename=incident-{ident}.patch"})

if __name__=="__main__":
    print("Sentinel running at http://127.0.0.1:8765",flush=True)
    serve(app,host="127.0.0.1",port=8765,threads=6,max_request_body_size=256000)