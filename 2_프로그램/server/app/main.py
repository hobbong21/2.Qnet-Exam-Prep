"""합격노트 API와 화면."""
import json
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import auth, config, db, qnet, study

STATIC = config.ROOT / "app" / "static"


def startup():
    db.init()
    with db.connect() as con:
        empty = not con.execute("SELECT 1 FROM quals LIMIT 1").fetchone()
    if empty:   # 저장해 둔 공식 목록으로 시작한다. 최신 목록은 찾기 화면에서 다시 받는다
        qnet.load_quals(qnet.parse_items((config.SEEDS_DIR / "qualifications.xml").read_bytes()))
    with db.connect() as con:
        for f in sorted(config.SEEDS_DIR.glob("*.csv")):
            good, bad = study.parse_questions(f.read_text(encoding="utf-8"))
            if bad:
                raise RuntimeError(f"{f.name}: {bad}")
            study.sync_seed(con, f.name.split("_")[0], good, "합격노트 자체 제작")


@asynccontextmanager
async def lifespan(_):
    startup()
    yield


app = FastAPI(title="합격노트", lifespan=lifespan)
app.include_router(auth.router)


@app.middleware("http")
async def always_check(request, call_next):
    """화면 파일이 바뀌면 브라우저가 옛 파일을 쓰지 않고 바로 새로 받게 한다."""
    r = await call_next(request)
    r.headers["Cache-Control"] = "no-cache"
    return r


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def is_practical(code: str) -> bool:
    return code.endswith("P")


def get_qual(con, code: str) -> dict:
    """종목. 코드 끝의 P(실기)는 떼고 찾는다."""
    row = con.execute("SELECT * FROM quals WHERE jm_cd=?", (code.removesuffix("P"),)).fetchone()
    if not row or is_practical(code) and not has_practical(dict(row)):
        raise HTTPException(404, "없는 종목입니다")
    return dict(row)


def has_practical(q: dict) -> bool:
    return q["kind"] == "국가기술자격" and q["grade"] != "기술사"


def spec_of(code: str) -> dict | None:
    return qnet.practical(code.removesuffix("P"), date.today()) if is_practical(code) else None


def get_exam(con, jm_cd: str) -> dict:
    row = con.execute("SELECT * FROM my_exams WHERE jm_cd=?", (jm_cd,)).fetchone()
    if not row:
        raise HTTPException(404, "내 시험에 없는 종목입니다")
    return {**dict(row), "subjects": json.loads(row["subjects"])}


# ---------- 종목 ----------

@app.get("/api/quals")
def quals(q: str = "", grade: str = "", field: str = "", page: int = 1, size: int = 30):
    where, args = ["1=1"], []
    for word in q.split():
        where.append("instr(lower(name), lower(?)) > 0")
        args.append(word)
    if grade == "전문자격":
        where.append("kind='국가전문자격'")
    elif grade:
        where.append("grade=? AND kind='국가기술자격'")
        args.append(grade)
    if field:
        where.append("field=?")
        args.append(field)
    w = " AND ".join(where)
    page, size = max(1, page), min(max(1, size), 100)
    with db.connect() as con:
        total = con.execute(f"SELECT count(*) FROM quals WHERE {w}", args).fetchone()[0]
        items = [dict(r) for r in con.execute(
            f"SELECT q.*, EXISTS(SELECT 1 FROM my_exams m WHERE m.jm_cd IN (q.jm_cd, q.jm_cd || 'P')) mine, "
            f"(SELECT count(*) FROM questions x WHERE x.jm_cd IN (q.jm_cd, q.jm_cd || 'P') AND x.hidden=0) questions "
            f"FROM quals q WHERE {w} ORDER BY name LIMIT ? OFFSET ?", [*args, size, (page - 1) * size])]
        fields = [r[0] for r in con.execute("SELECT DISTINCT field FROM quals WHERE field<>'' ORDER BY 1")]
    return {"total": total, "page": page, "size": size, "items": items, "fields": fields}


@app.post("/api/quals/refresh")
def refresh_quals():
    try:
        items = qnet.fetch("InquiryListNationalQualifcationSVC/getList")
    except qnet.QnetError as e:
        raise HTTPException(502, str(e))
    if len(items) < 100:   # 비정상으로 짧은 응답이 목록을 덮지 않게
        raise HTTPException(502, "Q-net 종목 목록이 비정상으로 짧아 반영하지 않았습니다")
    return {"count": qnet.load_quals(items)}


@app.get("/api/quals/{jm_cd}")
def qual_detail(jm_cd: str, refresh: bool = False):
    with db.connect() as con:
        q = get_qual(con, jm_cd)
        mine = {r[0] for r in con.execute("SELECT jm_cd FROM my_exams WHERE jm_cd IN (?,?)", (q["jm_cd"], q["jm_cd"] + "P"))}
        q.update(mine=q["jm_cd"] in mine, has_practical=has_practical(q), mine_practical=q["jm_cd"] + "P" in mine)
    return {"qual": q, "schedule": qnet.schedule(q, refresh), "info": qnet.info(q, refresh), "practical": qnet.practical(q["jm_cd"], date.today()), "today": date.today().isoformat()}


# ---------- 전체 일정 ----------

@app.get("/api/calendar")
def calendar():
    return {**qnet.calendar(), "sync": qnet.SYNC, "today": date.today().isoformat()}


@app.get("/api/calendar/sync")
def sync_status():
    return qnet.SYNC


@app.post("/api/calendar/sync")
def sync_calendar(everything: bool = False):
    """오래되었거나 아직 없는 일정을 뒤에서 받는다."""
    qnet.start_sync(everything)
    return qnet.SYNC


# ---------- 내 시험 ----------

class ExamIn(BaseModel):
    stage: str = Field("필기", min_length=1, max_length=20)
    exam_date: date | None = None
    daily: int = Field(20, ge=5, le=200)
    subjects: list[str] | None = None
    plan_start: date | None = None


@app.get("/api/exams")
def exams():
    with db.connect() as con:
        return [{**dict(r), "subjects": json.loads(r["subjects"])} for r in con.execute(
            "SELECT m.*, q.name || iif(m.jm_cd LIKE '%P', ' 실기', '') name, q.grade FROM my_exams m JOIN quals q ON q.jm_cd=rtrim(m.jm_cd, 'P') ORDER BY m.exam_date IS NULL, m.exam_date, m.created_at")]


@app.put("/api/exams/{jm_cd}")
def save_exam(jm_cd: str, body: ExamIn):
    with db.connect() as con:
        q = get_qual(con, jm_cd)
        old = con.execute("SELECT * FROM my_exams WHERE jm_cd=?", (jm_cd,)).fetchone()
        written = con.execute("SELECT exam_date FROM my_exams WHERE jm_cd=?", (q["jm_cd"],)).fetchone()
    if is_practical(jm_cd):
        body.stage = "실기"
    elif body.stage == "실기" and has_practical(q):
        raise HTTPException(422, "실기는 필기와 따로 넣어 주세요")
    if body.subjects is not None:
        subjects = list(dict.fromkeys(s.strip() for s in body.subjects if s.strip()))
    elif old:
        subjects = json.loads(old["subjects"])
    elif is_practical(jm_cd):
        subjects = (spec_of(jm_cd) or {}).get("subjects", [])
    else:
        subjects = qnet.info(q)["written"]["subjects"]
    new_date = body.exam_date.isoformat() if body.exam_date else None
    # 시험일이 바뀌면 계획을 오늘부터 다시 짠다
    start = old["plan_start"] if old and old["exam_date"] == new_date else date.today().isoformat()
    if body.plan_start:
        start = body.plan_start.isoformat()
    elif is_practical(jm_cd) and new_date and not (old and old["exam_date"] == new_date):
        # 필기를 함께 준비하면 실기 계획은 필기 다음 날 시작한다
        if written and written["exam_date"] and start <= written["exam_date"]:
            after = (date.fromisoformat(written["exam_date"]) + timedelta(days=1)).isoformat()
            start = after if after < new_date else start
    with db.connect() as con:
        con.execute(
            "INSERT INTO my_exams VALUES (?,?,?,?,?,?,?) ON CONFLICT(jm_cd) DO UPDATE SET stage=excluded.stage, "
            "exam_date=excluded.exam_date, daily=excluded.daily, subjects=excluded.subjects, plan_start=excluded.plan_start",
            (jm_cd, body.stage, new_date, body.daily, json.dumps(subjects, ensure_ascii=False), start, now()))
        return get_exam(con, jm_cd)


@app.delete("/api/exams/{jm_cd}")
def remove_exam(jm_cd: str):
    """내 시험에서만 뺀다. 문제와 푼 기록은 남는다."""
    with db.connect() as con:
        con.execute("DELETE FROM my_exams WHERE jm_cd=?", (jm_cd,))
    return {"ok": True}


@app.get("/api/exams/{jm_cd}/overview")
def overview(jm_cd: str):
    today, spec = date.today(), spec_of(jm_cd)
    with db.connect() as con:
        q, exam = get_qual(con, jm_cd), get_exam(con, jm_cd)
        past = study.history(con, jm_cd)
        rows = con.execute("SELECT id, subject FROM questions WHERE jm_cd=? AND hidden=0", (jm_cd,)).fetchall()
        names = study.subject_order(con, jm_cd, list({r["subject"] for r in rows}))
        done = {r["day"] for r in con.execute("SELECT day FROM plan_done WHERE jm_cd=?", (jm_cd,))}
        mocks = [{"id": r["id"], "at": r["finished_at"], **json.loads(r["result"])} for r in con.execute(
            "SELECT * FROM sessions WHERE jm_cd=? AND mode='mock' AND finished_at IS NOT NULL ORDER BY id DESC LIMIT 10", (jm_cd,))]
        open_mock = con.execute("SELECT id FROM sessions WHERE jm_cd=? AND mode='mock' AND finished_at IS NULL ORDER BY id DESC LIMIT 1", (jm_cd,)).fetchone()
    subjects = []
    for s in names:
        ids = [r["id"] for r in rows if r["subject"] == s]
        marks = [past[i][-1][1] if i in past else None for i in ids]   # 문제마다 마지막 결과 (답안지 그림)
        subjects.append({"name": s, "total": len(ids), "solved": sum(m is not None for m in marks),
                         "right": sum(m is True for m in marks), "marks": marks})
    dues = [d for h in past.values() if (d := study.review_due(h))]
    plan = []
    if exam["exam_date"]:
        args = date.fromisoformat(exam["plan_start"]), date.fromisoformat(exam["exam_date"]), exam["subjects"], exam["daily"]
        plan = study.make_practical_plan(*args, spec["drawing"]) if spec and "drawing" in spec else study.make_plan(*args)
        for p in plan:
            p["done"] = p["day"] in done
    sched = qnet.schedule(q)
    upcoming = sorted(({"round": r["name"], **e} for r in sched["data"] or [] for e in r["events"]
                       if e["end"] >= today.isoformat() and (e["stage"] == "실기" or not is_practical(jm_cd))),
                      key=lambda e: (e["start"], e["end"]))
    return {"qual": q, "exam": exam, "practical": spec, "has_practical": has_practical(q), "today": today.isoformat(), "subjects": subjects, "questions": len(rows),
            "solved_today": sum(d == today.isoformat() for h in past.values() for d, _ in h),
            "review_due": sum(d <= today for d in dues), "review_waiting": sum(d > today for d in dues),
            "plan": plan, "upcoming": upcoming, "schedule_stale": sched["stale"], "mocks": mocks,
            "open_mock": open_mock["id"] if open_mock else None}


class DoneIn(BaseModel):
    day: date
    done: bool


@app.post("/api/exams/{jm_cd}/plan-done")
def plan_done(jm_cd: str, body: DoneIn):
    with db.connect() as con:
        get_exam(con, jm_cd)
        if body.done:
            con.execute("INSERT OR IGNORE INTO plan_done VALUES (?,?)", (jm_cd, body.day.isoformat()))
        else:
            con.execute("DELETE FROM plan_done WHERE jm_cd=? AND day=?", (jm_cd, body.day.isoformat()))
    return {"ok": True}


# ---------- 문제 은행 ----------

class ImportIn(BaseModel):
    text: str = Field(max_length=5_000_000)
    source: str = Field("", max_length=200)
    dry_run: bool = True


@app.post("/api/bank/{jm_cd}/import")
def bank_import(jm_cd: str, body: ImportIn):
    good, bad = study.parse_questions(body.text)
    with db.connect() as con:
        get_qual(con, jm_cd)
        added = 0 if body.dry_run else study.add_questions(con, jm_cd, good, body.source.strip() or "가져온 문제")
    return {"valid": len(good), "added": added, "errors": bad[:50], "error_count": len(bad), "sample": good[:3]}


@app.get("/api/bank/{jm_cd}")
def bank(jm_cd: str, subject: str = "", q: str = "", page: int = 1):
    size, page = 20, max(1, page)
    w, args = "jm_cd=? AND hidden=0", [jm_cd]
    if subject:
        w += " AND subject=?"
        args.append(subject)
    if q.strip():
        w += " AND instr(lower(stem || choices || explanation), lower(?)) > 0"
        args.append(q.strip())
    with db.connect() as con:
        total = con.execute(f"SELECT count(*) FROM questions WHERE {w}", args).fetchone()[0]
        items = [{**dict(r), "choices": json.loads(r["choices"])} for r in con.execute(
            f"SELECT id, subject, stem, choices, answer, explanation, source, model FROM questions WHERE {w} ORDER BY id LIMIT ? OFFSET ?",
            [*args, size, (page - 1) * size])]
        names = study.subject_order(con, jm_cd, [r[0] for r in con.execute("SELECT DISTINCT subject FROM questions WHERE jm_cd=? AND hidden=0", (jm_cd,))])
    return {"total": total, "page": page, "size": size, "items": items, "subjects": names}


@app.delete("/api/questions/{qid}")
def hide_question(qid: int):
    with db.connect() as con:   # 푼 기록이 남아 있으므로 지우지 않고 숨긴다
        if not con.execute("UPDATE questions SET hidden=1 WHERE id=?", (qid,)).rowcount:
            raise HTTPException(404, "없는 문제입니다")
    return {"ok": True}


# ---------- 풀이 ----------

class SessionIn(BaseModel):
    jm_cd: str
    mode: Literal["practice", "review", "mock"]
    subject: str | None = None
    count: int = Field(20, ge=1, le=200)


class AnswerIn(BaseModel):
    question_id: int
    chosen: int = Field(ge=1, le=5)


@app.post("/api/sessions")
def new_session(body: SessionIn):
    with db.connect() as con:
        qual = get_qual(con, body.jm_cd)
    minutes, count, spec = None, body.count, spec_of(body.jm_cd)
    drawing = spec.get("drawing") if spec else None
    if drawing and body.subject == drawing and body.mode == "practice":   # 도면은 한 번에 한 과제, 실제 시험 시간으로
        count, minutes = 1, spec["drawing_minutes"]
    if body.mode == "mock" and is_practical(body.jm_cd):
        count = spec["per_subject"] if spec else study.MOCK_PER_SUBJECT
    elif body.mode == "mock":
        w = qnet.info(qual)["written"]
        with db.connect() as con:
            n_sub = con.execute("SELECT count(DISTINCT subject) FROM questions WHERE jm_cd=? AND hidden=0", (body.jm_cd,)).fetchone()[0] or 1
        count = w["per_subject"] or (w["total"] and -(-w["total"] // n_sub)) or study.MOCK_PER_SUBJECT
    with db.connect() as con:
        ids = study.pick(con, body.jm_cd, body.mode, None if body.mode == "mock" else body.subject, count, date.today(), drawing=drawing)
        if not ids:
            raise HTTPException(409, "오늘 복습할 문제가 없습니다" if body.mode == "review" else "풀 문제가 없습니다. 문제 은행에 문제를 넣어 주세요")
        if body.mode == "mock" and is_practical(body.jm_cd):
            full = spec and sum(spec["per_subject"].values())
            minutes = max(1, round(len(ids) * (spec["minutes"] / full if spec else 1.5)))
        elif body.mode == "mock":
            if w["total"]:
                ids = ids[:w["total"]]
            # 문제 수에 맞춰 실제 시험과 같은 속도로 시간을 준다
            if w["per_subject"] and w["minutes_per_subject"]:
                pace = w["minutes_per_subject"] / w["per_subject"]
            elif w["per_subject"] and w["minutes"] and w["subjects"]:
                pace = w["minutes"] / (w["per_subject"] * len(w["subjects"]))
            elif w["total"] and w["minutes"]:
                pace = w["minutes"] / w["total"]
            else:
                pace = 1.5
            minutes = max(1, round(len(ids) * pace))
        sid = con.execute("INSERT INTO sessions (jm_cd, mode, question_ids, minutes, started_at) VALUES (?,?,?,?,?)",
                          (body.jm_cd, body.mode, json.dumps(ids), minutes, now())).lastrowid
    return {"id": sid}


def load_session(con, sid: int) -> dict:
    row = con.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
    if not row:
        raise HTTPException(404, "없는 풀이입니다")
    return {**dict(row), "question_ids": json.loads(row["question_ids"]), "result": json.loads(row["result"]) if row["result"] else None}


@app.get("/api/sessions/{sid}")
def session(sid: int):
    with db.connect() as con:
        s = load_session(con, sid)
        s["name"] = get_qual(con, s["jm_cd"])["name"] + (" 실기" if is_practical(s["jm_cd"]) else "")
        ans = {r["question_id"]: dict(r) for r in con.execute("SELECT * FROM answers WHERE session_id=?", (sid,))}
        qs = []
        for qid in s.pop("question_ids"):
            q = dict(con.execute("SELECT id, subject, stem, choices, answer, explanation, source, model FROM questions WHERE id=?", (qid,)).fetchone())
            q["choices"] = json.loads(q["choices"])
            a = ans.get(qid)
            q["chosen"] = a["chosen"] if a else None
            if not s["finished_at"] and (s["mode"] == "mock" or not a):   # 채점 전에는 정답을 내려보내지 않는다
                del q["answer"], q["explanation"]
            qs.append(q)
    if s["minutes"] and not s["finished_at"]:
        s["seconds_left"] = max(0, round(s["minutes"] * 60 - (datetime.now() - datetime.fromisoformat(s["started_at"])).total_seconds()))
    return {**s, "questions": qs}


@app.post("/api/sessions/{sid}/answer")
def answer(sid: int, body: AnswerIn):
    with db.connect() as con:
        s = load_session(con, sid)
        if s["finished_at"]:
            raise HTTPException(409, "이미 끝난 풀이입니다")
        if body.question_id not in s["question_ids"]:
            raise HTTPException(404, "이 풀이에 없는 문제입니다")
        q = con.execute("SELECT * FROM questions WHERE id=?", (body.question_id,)).fetchone()
        if body.chosen > len(json.loads(q["choices"])):
            raise HTTPException(422, "없는 보기입니다")
        key = (sid, body.question_id)
        if s["mode"] == "mock":   # 제출 전에는 고칠 수 있고 채점하지 않는다
            con.execute("INSERT INTO answers VALUES (?,?,?,NULL,?) ON CONFLICT(session_id, question_id) DO UPDATE SET chosen=excluded.chosen, at=excluded.at",
                        (*key, body.chosen, now()))
            return {"saved": True}
        con.execute("INSERT OR IGNORE INTO answers VALUES (?,?,?,?,?)", (*key, body.chosen, int(body.chosen == q["answer"]), now()))
        chosen = con.execute("SELECT chosen FROM answers WHERE session_id=? AND question_id=?", key).fetchone()[0]
    return {"chosen": chosen, "answer": q["answer"], "correct": chosen == q["answer"], "explanation": q["explanation"]}


@app.post("/api/sessions/{sid}/finish")
def finish(sid: int):
    with db.connect() as con:
        s = load_session(con, sid)
        if s["finished_at"]:
            return s["result"]
        qual = get_qual(con, s["jm_cd"])
    floor = qnet.info(qual)["written"]["subject_floor"] if s["mode"] == "mock" and not is_practical(s["jm_cd"]) else None
    spec = spec_of(s["jm_cd"])
    with db.connect() as con:
        con.execute("UPDATE answers SET correct=(chosen=(SELECT answer FROM questions q WHERE q.id=question_id)) WHERE session_id=? AND correct IS NULL", (sid,))
        ans = {r["question_id"]: bool(r["correct"]) for r in con.execute("SELECT * FROM answers WHERE session_id=?", (sid,))}
        subj = {i: con.execute("SELECT subject FROM questions WHERE id=?", (i,)).fetchone()[0] for i in s["question_ids"]}
        # 모의고사는 안 푼 문제를 틀린 것으로, 연습은 푼 문제만 센다
        rows = [(subj[i], ans.get(i, False)) for i in s["question_ids"] if s["mode"] == "mock" or i in ans]
        result = {**study.grade(rows, floor), "right": sum(ok for _, ok in rows), "total": len(rows)}
        if spec and s["mode"] == "mock":
            result["points"], result["full"] = round(result["score"] * spec["points"] / 100, 1), spec["points"]
        con.execute("UPDATE sessions SET finished_at=?, result=? WHERE id=? AND finished_at IS NULL", (now(), json.dumps(result, ensure_ascii=False), sid))
    return result


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
