"""Flask app: auth, API, static SPA."""
import hashlib
import hmac
import json
import logging
import os
import re
import time
from functools import wraps

from flask import Flask, jsonify, request, send_from_directory, send_file, abort, make_response

from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.wsgi import LimitedStream

from . import office, store, worker
from .catalog import SKILLS, SUBJECTS, LEVELS, LEVEL_ORDER, FOCUSES, SKILL_IDS
from .docx_export import html_to_docx

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
PUBLIC = os.path.join(os.path.dirname(__file__), "..", "public")
PASSWORD = os.environ.get("APP_PASSWORD", "")
SECRET = (os.environ.get("SESSION_SECRET") or hashlib.sha256(("se-trainer" + PASSWORD).encode()).hexdigest()).encode()
SESSION_DAYS = int(os.environ.get("SESSION_DAYS", "30"))
if not PASSWORD:
    raise SystemExit("APP_PASSWORD is not set. Copy .env.example to .env and set it.")

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").rstrip("/")
store.init()
worker.start()

# ---- auth ----------------------------------------------------------------------
_fails = {}


def _sign(exp):
    return hmac.new(SECRET, f"v1|{exp}".encode(), hashlib.sha256).hexdigest()


def _valid(tok):
    try:
        exp, sig = tok.split(".", 1)
        return int(exp) > time.time() and hmac.compare_digest(sig, _sign(exp))
    except (ValueError, AttributeError):
        return False


def authed(f):
    @wraps(f)
    def w(*a, **k):
        if not _valid(request.cookies.get("sid", "")):
            return jsonify(error="auth"), 401
        if request.method in ("POST", "PUT", "DELETE") and not request.is_json \
                and request.mimetype != "application/octet-stream":
            return jsonify(error="JSON required"), 415
        return f(*a, **k)
    return w


def _ip():
    return request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[0].strip()


@app.post("/api/login")
def login():
    ip, t = _ip(), time.time()
    fails = [x for x in _fails.get(ip, []) if t - x < 600]
    _fails[ip] = fails
    if len(fails) >= 5:
        return jsonify(error="Too many attempts. Wait 10 minutes."), 429
    pw = (request.get_json(silent=True) or {}).get("password", "")
    if not hmac.compare_digest(pw.encode(), PASSWORD.encode()):
        fails.append(t)
        time.sleep(0.5)
        return jsonify(error="Wrong password"), 401
    _fails.pop(ip, None)
    exp = str(int(t + SESSION_DAYS * 86400))
    r = make_response(jsonify(ok=True))
    secure = request.is_secure or request.headers.get("X-Forwarded-Proto") == "https"
    r.set_cookie("sid", f"{exp}.{_sign(exp)}", max_age=SESSION_DAYS * 86400, httponly=True,
                 samesite="Lax", secure=secure)
    return r


@app.post("/api/logout")
def logout():
    r = make_response(jsonify(ok=True))
    r.delete_cookie("sid")
    return r


@app.after_request
def headers(r):
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Referrer-Policy"] = "same-origin"
    r.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; frame-ancestors 'none'")
    if request.path.startswith("/api/"):
        r.headers["Cache-Control"] = "no-store"
    return r


# ---- meta / settings -----------------------------------------------------------

@app.get("/api/meta")
@authed
def meta():
    return jsonify(
        skills=[{"id": a, "name": b} for a, b in SKILLS],
        subjects=[{"id": s[0], "name": s[1], "skills": s[2], "desc": s[3]} for s in SUBJECTS],
        levels=[{"id": k, "name": LEVELS[k][0], "lo": LEVELS[k][1], "hi": LEVELS[k][2],
                 "threshold": LEVELS[k][3], "desc": LEVELS[k][4]} for k in LEVEL_ORDER],
        focuses=[{"id": k, "name": v[0], "desc": v[1]} for k, v in FOCUSES.items()],
        settings=store.get_settings(),
        claude={"available": worker.claude_available(), "mock": worker.MOCK,
                "model_generate": worker.MODEL_GEN, "model_grade": worker.MODEL_GRADE},
    )


@app.put("/api/settings")
@authed
def put_settings():
    d = request.get_json()
    clean = {}
    for k in ("target_level", "default_level"):
        if d.get(k) in LEVELS:
            clean[k] = d[k]
    if d.get("default_focus") in FOCUSES:
        clean["default_focus"] = d["default_focus"]
    store.set_settings(clean)
    return jsonify(settings=store.get_settings())


@app.post("/api/recalibrate")
@authed
def recalibrate():
    lv = request.get_json().get("level")
    if lv not in LEVELS:
        abort(400)
    store.recalibrate(lv)
    return jsonify(ok=True)


@app.get("/api/claude/test")
@authed
def claude_test():
    return jsonify(worker.test_claude())


# ---- dashboard -----------------------------------------------------------------

def level_of(r):
    lab = LEVELS["intern"][0]
    for k in LEVEL_ORDER:
        if r >= LEVELS[k][1]:
            lab = LEVELS[k][0]
    return lab


@app.get("/api/dashboard")
@authed
def dashboard():
    st = store.get_settings()
    ratings = store.get_ratings()
    ov = store.overall(ratings)
    tgt = st.get("target_level", "intern")
    hist = [{"ts": h["ts"], "attempt_id": h["attempt_id"], "overall": h["overall"],
             "ratings": json.loads(h["ratings"])} for h in store.q("SELECT * FROM overall_history ORDER BY id")]
    recent = store.q(
        "SELECT a.id,a.status,a.score,a.started_at,a.graded_at,p.title,p.subject,p.level,p.difficulty "
        "FROM attempts a JOIN problems p ON p.id=a.problem_id ORDER BY a.id DESC LIMIT 8")
    stats = store.q("SELECT COUNT(*) n, AVG(score) avg FROM attempts WHERE status='graded'", one=True)
    last10 = store.q("SELECT AVG(score) avg FROM (SELECT score FROM attempts WHERE status='graded' ORDER BY id DESC LIMIT 10)", one=True)
    counts = store.q("SELECT n, skill FROM ratings")
    return jsonify(
        ratings=ratings, counts={c["skill"]: c["n"] for c in counts}, overall=ov,
        overall_level=level_of(ov), target_level=tgt,
        readiness=min(100.0, 100.0 * ov / LEVELS[tgt][3]),
        history=hist, recent=recent, graded=stats["n"], avg_score=stats["avg"], avg_last10=last10["avg"],
        recommended=store.weakest_subject(), queue=worker.queue_size(),
    )


# ---- problems / attempts -------------------------------------------------------

@app.post("/api/generate")
@authed
def generate():
    d = request.get_json()
    st = store.get_settings()
    subject = d.get("subject", "adaptive")
    level = d.get("level") or st["default_level"]
    focus = d.get("focus") or st["default_focus"]
    if (subject != "adaptive" and subject not in {s[0] for s in SUBJECTS}) or level not in LEVELS or focus not in FOCUSES:
        abort(400)
    if not worker.claude_available():
        return jsonify(error="Claude CLI is not available in this container."), 503
    jid = store.x("INSERT INTO gen_jobs(created_at,status,params) VALUES(?,?,?)",
                  (store.now(), "queued", json.dumps({"subject": subject, "level": level, "focus": focus})))
    worker.enqueue("gen", jid)
    return jsonify(job_id=jid, queue=worker.queue_size())


@app.get("/api/jobs/<int:jid>")
@authed
def job(jid):
    j = store.q("SELECT id,status,attempt_id,error FROM gen_jobs WHERE id=?", (jid,), one=True)
    if not j:
        abort(404)
    return jsonify(j)


@app.get("/api/attempts")
@authed
def attempts():
    return jsonify(store.q(
        "SELECT a.id,a.problem_id,a.status,a.score,a.started_at,a.updated_at,a.submitted_at,a.graded_at,"
        "p.title,p.subject,p.level,p.focus,p.difficulty FROM attempts a JOIN problems p ON p.id=a.problem_id "
        "ORDER BY a.id DESC"))


def _attempt(aid):
    a = store.q("SELECT * FROM attempts WHERE id=?", (aid,), one=True)
    if not a:
        abort(404)
    return a


@app.get("/api/attempts/<int:aid>")
@authed
def get_attempt(aid):
    a = _attempt(aid)
    p = store.q("SELECT * FROM problems WHERE id=?", (a["problem_id"],), one=True)
    data = json.loads(p.pop("data"))
    if a["status"] != "graded":
        data.pop("reference_notes", None)
    a["feedback"] = json.loads(a["feedback"]) if a["feedback"] else None
    a["sheet"] = json.loads(a["sheet"]) if a["sheet"] else None
    others = store.q("SELECT id,status,score,started_at FROM attempts WHERE problem_id=? ORDER BY id", (p["id"],))
    return jsonify(attempt=a, problem=dict(p, **data), attempts=others, queue=worker.queue_size())


def _save(aid, d):
    sets, args = [], []
    if "text_answer" in d:
        sets.append("text_answer=?"); args.append(str(d["text_answer"])[:200000])
    if "doc_html" in d:
        sets.append("doc_html=?"); args.append(str(d["doc_html"])[:2000000])
    if "sheet" in d:
        sets.append("sheet=?"); args.append(json.dumps(d["sheet"])[:2000000])
    if sets:
        store.x(f"UPDATE attempts SET {','.join(sets)}, updated_at=? WHERE id=?", (*args, store.now(), aid))


@app.put("/api/attempts/<int:aid>")
@authed
def save_attempt(aid):
    a = _attempt(aid)
    if a["status"] not in ("draft", "error"):
        return jsonify(error="Submitted work is read-only. Use Retry."), 409
    _save(aid, request.get_json())
    return jsonify(ok=True)


@app.post("/api/attempts/<int:aid>/submit")
@authed
def submit(aid):
    a = _attempt(aid)
    if a["status"] not in ("draft", "error"):
        return jsonify(error="Already submitted."), 409
    if not worker.claude_available():
        return jsonify(error="Claude CLI is not available in this container."), 503
    _save(aid, request.get_json())
    store.x("UPDATE attempts SET status='grading', submitted_at=?, error=NULL WHERE id=?", (store.now(), aid))
    worker.enqueue("grade", aid)
    return jsonify(ok=True, queue=worker.queue_size())


@app.delete("/api/attempts/<int:aid>")
@authed
def delete_attempt(aid):
    a = _attempt(aid)
    if a["status"] not in ("draft", "error"):
        return jsonify(error="Only unfinished problems can be deleted."), 409
    office.remove_files(aid)
    store.x("DELETE FROM attempts WHERE id=?", (aid,))
    if not store.q("SELECT 1 FROM attempts WHERE problem_id=?", (a["problem_id"],)):
        store.x("DELETE FROM problems WHERE id=?", (a["problem_id"],))
    return jsonify(ok=True)


@app.post("/api/attempts/<int:aid>/retry")
@authed
def retry(aid):
    a = _attempt(aid)
    p = store.q("SELECT data FROM problems WHERE id=?", (a["problem_id"],), one=True)
    nid = worker.new_attempt(a["problem_id"], json.loads(p["data"]))
    return jsonify(attempt_id=nid)


@app.post("/api/export/docx")
@authed
def export_docx():
    d = request.get_json()
    name = re.sub(r"[^A-Za-z0-9 _-]", "", d.get("filename") or "document")[:80] or "document"
    buf = html_to_docx(d.get("html", ""), d.get("title"))
    return send_file(buf, as_attachment=True, download_name=f"{name}.docx",
                     mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


# ---- static --------------------------------------------------------------------

# ---- real Office files (WebDAV + upload) ------------------------------------------

def _base_url():
    return (PUBLIC_URL + "/") if PUBLIC_URL else request.host_url


def _kind(kind):
    if kind not in office.KINDS:
        abort(404)
    return kind


def _title(a):
    p = store.q("SELECT title FROM problems WHERE id=?", (a["problem_id"],), one=True)
    return p["title"] if p else "work"


@app.get("/api/attempts/<int:aid>/office")
@authed
def office_status(aid):
    a = _attempt(aid)
    return jsonify(files=office.status(aid, _base_url()), editable=a["status"] in ("draft", "error"))


@app.post("/api/attempts/<int:aid>/office/<kind>/start")
@authed
def office_start(aid, kind):
    a = _attempt(aid)
    if a["status"] not in ("draft", "error"):
        return jsonify(error="Submitted work is read-only."), 409
    _save(aid, request.get_json(silent=True) or {})  # latest built-in content becomes the starting file
    office.create(aid, _kind(kind), _title(a), store.q("SELECT * FROM attempts WHERE id=?", (aid,), one=True))
    return jsonify(files=office.status(aid, _base_url()))


@app.put("/api/attempts/<int:aid>/office/<kind>")
@authed
def office_upload(aid, kind):
    a = _attempt(aid)
    if a["status"] not in ("draft", "error"):
        return jsonify(error="Submitted work is read-only."), 409
    try:
        office.save_upload(aid, _kind(kind), _title(a), request.get_data())
    except ValueError as e:
        return jsonify(error=str(e)), 400
    store.x("UPDATE attempts SET updated_at=? WHERE id=?", (store.now(), aid))
    return jsonify(files=office.status(aid, _base_url()))


@app.delete("/api/attempts/<int:aid>/office/<kind>")
@authed
def office_remove(aid, kind):
    a = _attempt(aid)
    if a["status"] not in ("draft", "error"):
        return jsonify(error="Submitted work is read-only."), 409
    office.remove_files(aid, _kind(kind))
    return jsonify(files=office.status(aid, _base_url()))


@app.get("/api/attempts/<int:aid>/office/<kind>/download")
@authed
def office_download(aid, kind):
    _attempt(aid)
    f = office.find_file(aid, _kind(kind))
    if not f:
        abort(404)
    return send_file(f, as_attachment=True, download_name=os.path.basename(f))


@app.get("/healthz")
def health():
    return "ok"


@app.get("/")
@app.get("/<path:path>")
def static_files(path="index.html"):
    if path.startswith("api/"):
        abort(404)
    full = os.path.normpath(os.path.join(PUBLIC, path))
    if not full.startswith(os.path.normpath(PUBLIC)) or not os.path.isfile(full):
        path = "index.html"
    r = send_from_directory(PUBLIC, path)
    if path in ("index.html", "sw.js"):
        r.headers["Cache-Control"] = "no-cache"
    return r


# ---- WSGI stack: proxy headers -> /dav (WebDAV for desktop Office) | Flask ---------
_flask_wsgi = app.wsgi_app
_dav = office.make_dav_app()


def _dispatch(environ, start_response):
    path = environ.get("PATH_INFO", "")
    if path == "/dav" or path.startswith("/dav/"):
        environ["SCRIPT_NAME"] = environ.get("SCRIPT_NAME", "") + "/dav"
        environ["PATH_INFO"] = path[4:] or "/"
        try:  # bound the body so the DAV server never reads past it on keep-alive sockets
            n = int(environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            n = 0
        if n > 25 * 1024 * 1024:
            start_response("413 Payload Too Large", [("Content-Type", "text/plain")])
            return [b"Too large"]
        if environ.get("CONTENT_LENGTH"):
            environ["wsgi.input"] = LimitedStream(environ["wsgi.input"], n)
        return _dav(environ, start_response)
    return _flask_wsgi(environ, start_response)


app.wsgi_app = ProxyFix(_dispatch, x_for=1, x_proto=1, x_host=1, x_port=1)
