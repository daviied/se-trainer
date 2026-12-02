"""Runs the Claude Code CLI (subscription auth, no API billing) for problem generation and grading."""
import json
import logging
import os
import queue
import random
import re
import shutil
import subprocess
import tempfile
import threading
from html.parser import HTMLParser

from . import store
from .catalog import gen_prompt, grade_prompt, SKILL_IDS, SUBJECT_MAP, LEVELS, FOCUSES

log = logging.getLogger("worker")
CLAUDE_BIN = os.environ.get("CLAUDE_BIN", "claude")
MODEL_GEN = os.environ.get("CLAUDE_MODEL_GENERATE", "sonnet")
MODEL_GRADE = os.environ.get("CLAUDE_MODEL_GRADE", "opus")
TIMEOUT = int(os.environ.get("CLAUDE_TIMEOUT", "600"))
MOCK = os.environ.get("CLAUDE_MOCK", "0") == "1"
NO_TOOLS = "Bash,Edit,Write,Read,Glob,Grep,WebFetch,WebSearch,Task,NotebookEdit,TodoWrite"

_q = queue.Queue()
state = {"busy": None, "last_error": None}


class ClaudeError(Exception):
    pass


def claude_available():
    return MOCK or shutil.which(CLAUDE_BIN) is not None


def run_claude(prompt, model):
    if MOCK:
        return None
    if not shutil.which(CLAUDE_BIN):
        raise ClaudeError("Claude CLI not found in the container.")
    env = dict(os.environ)
    env.pop("ANTHROPIC_API_KEY", None)  # never fall back to API billing
    cmd = [CLAUDE_BIN, "-p", "--output-format", "json", "--model", model,
           "--disallowedTools", NO_TOOLS]
    with tempfile.TemporaryDirectory() as d:
        try:
            p = subprocess.run(cmd, input=prompt, capture_output=True, text=True,
                               timeout=TIMEOUT, cwd=d, env=env, encoding="utf-8")
        except subprocess.TimeoutExpired:
            raise ClaudeError(f"Claude timed out after {TIMEOUT}s.")
    try:
        out = json.loads(p.stdout)
    except json.JSONDecodeError:
        raise ClaudeError((p.stderr or p.stdout or "No output from Claude CLI.")[-800:])
    if out.get("is_error"):
        raise ClaudeError(str(out.get("result") or out)[-800:])
    return out.get("result", "")


def parse_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b < 0:
        raise ValueError("no JSON object")
    return json.loads(text[a:b + 1])


def ask_json(prompt, model):
    last = None
    for attempt in range(2):
        txt = run_claude(prompt if attempt == 0 else prompt + "\n\nIMPORTANT: your last reply was not valid JSON. Output only the JSON object.", model)
        try:
            return parse_json(txt)
        except (ValueError, json.JSONDecodeError) as e:
            last = e
    raise ClaudeError(f"Claude returned invalid JSON: {last}")


# ---- submission to text --------------------------------------------------------

class _H2T(HTMLParser):
    def __init__(self):
        super().__init__()
        self.out, self.row, self.cell, self.in_cell = [], None, [], False

    def handle_starttag(self, tag, attrs):
        if tag in ("h1", "h2", "h3", "h4"):
            self.out.append("\n" + "#" * int(tag[1]) + " ")
        elif tag == "li":
            self.out.append("\n- ")
        elif tag in ("p", "div", "br"):
            self.out.append("\n")
        elif tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self.in_cell, self.cell = True, []
        elif tag in ("b", "strong"):
            self._emit("**")

    def handle_endtag(self, tag):
        if tag in ("td", "th"):
            self.in_cell = False
            if self.row is not None:
                self.row.append("".join(self.cell).strip().replace("|", "/"))
        elif tag == "tr" and self.row is not None:
            self.out.append("\n| " + " | ".join(self.row) + " |")
            self.row = None
        elif tag in ("b", "strong"):
            self._emit("**")
        elif tag in ("p", "h1", "h2", "h3", "h4", "table", "ul", "ol"):
            self.out.append("\n")

    def _emit(self, s):
        (self.cell if self.in_cell else self.out).append(s)

    def handle_data(self, data):
        self._emit(re.sub(r"\s+", " ", data))


def html_to_text(html):
    p = _H2T()
    p.feed(html or "")
    return re.sub(r"\n{3,}", "\n\n", "".join(p.out)).strip()


def col_name(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def sheet_to_text(sheet_json):
    try:
        sh = json.loads(sheet_json) if isinstance(sheet_json, str) else sheet_json
    except json.JSONDecodeError:
        return ""
    if not sh:
        return ""
    data, values = sh.get("data") or [], sh.get("values") or []
    rows, formulas = [], []
    last_row = 0
    for r, row in enumerate(data):
        if any(str(c).strip() for c in row):
            last_row = r + 1
    last_col = 0
    for row in data[:last_row]:
        for c, v in enumerate(row):
            if str(v).strip():
                last_col = max(last_col, c + 1)
    if not last_row:
        return ""
    rows.append("|   | " + " | ".join(col_name(c) for c in range(last_col)) + " |")
    for r in range(last_row):
        cells = []
        for c in range(last_col):
            raw = str(data[r][c]) if c < len(data[r]) else ""
            val = str(values[r][c]) if r < len(values) and c < len(values[r]) else raw
            if raw.startswith("="):
                formulas.append(f"{col_name(c)}{r + 1}: {raw} -> {val}")
            cells.append(val.replace("|", "/"))
        rows.append(f"| {r + 1} | " + " | ".join(cells) + " |")
    out = "\n".join(rows)
    if formulas:
        out += "\n\nFormulas:\n" + "\n".join(formulas)
    return out


def submission_text(att, deliverables):
    parts = []
    if (att.get("text_answer") or "").strip():
        parts.append("## Text answer\n" + att["text_answer"].strip())
    from . import office
    wfile = office.find_file(att["id"], "docx")
    if wfile:
        doc = office.docx_text(wfile)
        if doc:
            parts.append("## Word document (.docx)\n" + doc)
    else:
        doc = html_to_text(att.get("doc_html"))
        if doc:
            parts.append("## Document workspace\n" + doc)
    xfile = office.find_file(att["id"], "xlsx")
    if xfile:
        parts.append("## Excel workbook (.xlsx; values shown, formulas listed below each sheet)\n" + office.xlsx_text(xfile))
    else:
        sheet = sheet_to_text(att.get("sheet"))
        if sheet:
            parts.append("## Spreadsheet workspace (values; formulas listed below)\n" + sheet)
    return "\n\n".join(parts) or "(empty submission)"


# ---- jobs ----------------------------------------------------------------------

def mock_problem(subject, level):
    s = SUBJECT_MAP[subject]
    return {
        "title": f"[Mock] {s[1]} warm-up",
        "scenario": "Mock mode is on (CLAUDE_MOCK=1). This is placeholder content.\n\n| Item | Power (W) |\n|---|---|\n| Radio | 45 |\n| Display | 30 |",
        "tasks": ["Total the power and add 20% margin.", "Write one requirement for the power supply."],
        "deliverables": {"text": True, "doc": True, "sheet": True},
        "deliverable_notes": "Budget in the spreadsheet, requirement in the document.",
        "doc_template": "<h2>Requirement</h2><p></p>",
        "sheet_starter": [["Item", "Power (W)"], ["Radio", 45], ["Display", 30], ["Total", ""], ["With 20% margin", ""]],
        "skills": s[2],
        "rubric": [{"criterion": "Correct budget", "skill": s[2][0], "points": 60},
                   {"criterion": "Requirement quality", "skill": s[2][-1], "points": 40}],
        "reference_notes": "Total 75 W, with margin 90 W.",
        "estimated_minutes": 10,
    }


def mock_grade(problem):
    sc = random.randint(55, 92)
    skills = {r["skill"]: max(0, min(100, sc + random.randint(-10, 10))) for r in problem.get("rubric", [])}
    return {"score": sc,
            "rubric": [dict(r, awarded=round(r["points"] * sc / 100), comment="Mock comment.") for r in problem.get("rubric", [])],
            "skill_scores": skills, "summary": "Mock grading result.",
            "strengths": ["Mock strength"], "improvements": ["Mock improvement"],
            "line_feedback": [], "model_answer": "**Mock** model answer.", "next_focus": "Margins."}


def clean_problem(p, subject):
    p.setdefault("tasks", [])
    p["tasks"] = [str(t) for t in p["tasks"]]
    d = p.get("deliverables") or {}
    p["deliverables"] = {k: bool(d.get(k)) for k in ("text", "doc", "sheet")}
    if not any(p["deliverables"].values()):
        p["deliverables"]["doc"] = True
    p["deliverables"]["text"] = True  # always allow notes/short answers
    p["skills"] = [s for s in p.get("skills", []) if s in SKILL_IDS] or SUBJECT_MAP[subject][2]
    rub = [r for r in p.get("rubric", []) if isinstance(r, dict)]
    for r in rub:
        if r.get("skill") not in SKILL_IDS:
            r["skill"] = p["skills"][0]
    p["rubric"] = rub
    st = p.get("sheet_starter")
    p["sheet_starter"] = st if isinstance(st, list) and all(isinstance(r, list) for r in st) else []
    p["doc_template"] = p.get("doc_template") or ""
    return p


def do_generate(job_id):
    job = store.q("SELECT * FROM gen_jobs WHERE id=?", (job_id,), one=True)
    if not job or job["status"] not in ("queued", "running"):
        return
    params = json.loads(job["params"])
    subject, level, focus = params["subject"], params["level"], params["focus"]
    store.x("UPDATE gen_jobs SET status='running' WHERE id=?", (job_id,))
    try:
        if subject == "adaptive":
            subject = store.weakest_subject()
        diff = store.target_difficulty(subject, level)
        recent = store.q("SELECT title FROM problems ORDER BY id DESC LIMIT 15")
        notes = [json.loads(r["feedback"]).get("next_focus", "") for r in store.q(
            "SELECT a.feedback FROM attempts a JOIN problems p ON p.id=a.problem_id "
            "WHERE a.status='graded' AND p.subject=? ORDER BY a.id DESC LIMIT 3", (subject,))]
        if MOCK:
            prob = mock_problem(subject, level)
        else:
            prob = ask_json(gen_prompt(subject, level, focus, diff, store.get_ratings(),
                                       [r["title"] for r in recent], [n for n in notes if n]), MODEL_GEN)
        prob = clean_problem(prob, subject)
        pid = store.x("INSERT INTO problems(created_at,subject,level,focus,difficulty,title,source,data) VALUES(?,?,?,?,?,?,?,?)",
                      (store.now(), subject, level, focus, diff, prob.get("title", "Untitled"),
                       "mock" if MOCK else "claude", json.dumps(prob)))
        aid = new_attempt(pid, prob)
        store.x("UPDATE gen_jobs SET status='done', attempt_id=? WHERE id=?", (aid, job_id))
    except Exception as e:  # noqa: BLE001
        log.exception("generate failed")
        store.x("UPDATE gen_jobs SET status='error', error=? WHERE id=?", (str(e)[:1000], job_id))


def new_attempt(pid, prob):
    sheet = json.dumps({"data": prob.get("sheet_starter") or []}) if prob["deliverables"].get("sheet") else ""
    return store.x("INSERT INTO attempts(problem_id,started_at,updated_at,status,doc_html,sheet) VALUES(?,?,?,?,?,?)",
                   (pid, store.now(), store.now(), "draft", prob.get("doc_template", ""), sheet))


def do_grade(attempt_id):
    att = store.q("SELECT * FROM attempts WHERE id=?", (attempt_id,), one=True)
    if not att or att["status"] != "grading":
        return
    prob_row = store.q("SELECT * FROM problems WHERE id=?", (att["problem_id"],), one=True)
    prob = json.loads(prob_row["data"])
    try:
        if MOCK:
            fb = mock_grade(prob)
        else:
            fb = ask_json(grade_prompt(prob, prob_row["level"], submission_text(att, prob["deliverables"])), MODEL_GRADE)
        score = max(0.0, min(100.0, float(fb.get("score", 0))))
        fb["score"] = score
        skill_scores = {k: v for k, v in (fb.get("skill_scores") or {}).items() if k in SKILL_IDS}
        if not skill_scores:
            skill_scores = {s: score for s in prob["skills"]}
        fb["skill_scores"] = skill_scores
        if not att["rated"]:
            fb["rating_changes"] = store.apply_grade(attempt_id, prob_row["difficulty"], skill_scores)
        store.x("UPDATE attempts SET status='graded', graded_at=?, score=?, feedback=?, error=NULL WHERE id=?",
                (store.now(), score, json.dumps(fb), attempt_id))
    except Exception as e:  # noqa: BLE001
        log.exception("grade failed")
        store.x("UPDATE attempts SET status='error', error=? WHERE id=?", (str(e)[:1000], attempt_id))


def _loop():
    while True:
        kind, ident = _q.get()
        state["busy"] = f"{kind}:{ident}"
        try:
            (do_generate if kind == "gen" else do_grade)(ident)
        finally:
            state["busy"] = None
            _q.task_done()


def enqueue(kind, ident):
    _q.put((kind, ident))


def queue_size():
    return _q.qsize() + (1 if state["busy"] else 0)


def start():
    for r in store.q("SELECT id FROM gen_jobs WHERE status IN ('queued','running') ORDER BY id"):
        enqueue("gen", r["id"])
    for r in store.q("SELECT id FROM attempts WHERE status='grading' ORDER BY id"):
        enqueue("grade", r["id"])
    threading.Thread(target=_loop, daemon=True).start()


def test_claude():
    if MOCK:
        return {"ok": True, "detail": "Mock mode (CLAUDE_MOCK=1)."}
    try:
        txt = run_claude("Reply with exactly: OK", MODEL_GEN)
        return {"ok": "OK" in (txt or ""), "detail": (txt or "")[:200]}
    except ClaudeError as e:
        return {"ok": False, "detail": str(e)}


__all__ = ["enqueue", "start", "test_claude", "new_attempt", "LEVELS", "FOCUSES"]
