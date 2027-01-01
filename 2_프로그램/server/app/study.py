"""학습 규칙: 문제 가져오기 · 출제 · 채점 · 복습 간격 · 계획. 화면과 무관한 계산만 둔다."""
import csv
import hashlib
import io
import json
import random
import re
from datetime import date, timedelta

REVIEW_DAYS = [1, 3, 7]      # 틀린 뒤 1일, 그다음 맞힐 때마다 3일·7일 뒤에 다시. 세 번 이어 맞히면 졸업
MOCK_PER_SUBJECT = 20
SELF_GRADE = ("맞음", "틀림")


# ---------- 문제 가져오기 ----------

def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def question_hash(stem: str, choices: list[str]) -> str:
    return hashlib.sha256("\x1f".join([_norm(stem), *map(_norm, choices)]).encode()).hexdigest()[:24]


def parse_questions(text: str) -> tuple[list[dict], list[dict]]:
    """JSON 목록, CSV, 엑셀에서 복사한 표(탭)를 읽는다. (문제, 오류) 를 돌려준다."""
    text = text.lstrip("\ufeff").strip()
    if not text:
        return [], [{"line": 0, "reason": "내용이 비어 있습니다"}]
    rows: list[tuple[int, dict]] = []
    if text[0] in "[{":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            return [], [{"line": e.lineno, "reason": "JSON 형식이 맞지 않습니다"}]
        for n, d in enumerate(data if isinstance(data, list) else [data], 1):
            if isinstance(d, dict):
                d = {**d, **{f"보기{k}": c for k, c in enumerate(d.get("보기") or [], 1)}}
            rows.append((n, d if isinstance(d, dict) else {}))
    else:
        head = text.splitlines()[0]
        reader = csv.DictReader(io.StringIO(text), delimiter="\t" if "\t" in head else ",")
        names = [(f or "").strip() for f in reader.fieldnames or []]
        missing = [c for c in (("과목", "문제") if "모범답안" in names else ("과목", "문제", "보기1", "보기2", "정답")) if c not in names]
        if missing:
            return [], [{"line": 1, "reason": "첫 줄에 " + ", ".join(missing) + " 칸이 없습니다"}]
        reader.fieldnames = names
        try:
            rows = [(reader.line_num, r) for r in reader]
        except csv.Error:
            return [], [{"line": reader.line_num, "reason": "표 형식이 맞지 않습니다"}]
    good, bad = [], []
    for line, r in rows:
        get = lambda k: str(r.get(k) if r.get(k) is not None else "").strip()   # noqa: E731
        choices = [get(f"보기{k}") for k in range(1, 6)]
        while choices and not choices[-1]:
            choices.pop()
        model = "" if choices else get("모범답안")
        if model:   # 필답형: 답을 쓴 뒤 모범답안을 보고 스스로 채점한다
            choices = list(SELF_GRADE)
        ans = "1" if model else get("정답").translate(str.maketrans("①②③④⑤", "12345"))
        reason = None
        if not get("과목") or not get("문제"):
            reason = "과목이나 문제가 비어 있습니다"
        elif len(choices) < 2 or not all(choices):
            reason = "보기는 2개 이상, 중간에 빈칸 없이 넣어야 합니다"
        elif not re.fullmatch(r"[1-5]", ans) or int(ans) > len(choices):
            reason = "정답은 보기 번호여야 합니다"
        if reason:
            bad.append({"line": line, "reason": reason})
            continue
        good.append({"subject": get("과목"), "stem": get("문제"), "choices": choices, "answer": int(ans),
                     "explanation": get("해설"), "source": get("출처"), "model": model})
    return good, bad


def add_questions(con, jm_cd: str, items: list[dict], source: str = "") -> int:
    n = 0
    for q in items:
        n += con.execute(
            "INSERT OR IGNORE INTO questions (jm_cd, subject, stem, choices, answer, explanation, source, hash, model) VALUES (?,?,?,?,?,?,?,?,?)",
            (jm_cd, q["subject"], q["stem"], json.dumps(q["choices"], ensure_ascii=False), q["answer"],
             q["explanation"], q["source"] or source, question_hash(q["stem"], q["choices"]), q["model"])).rowcount
    return n


def sync_seed(con, jm_cd: str, items: list[dict], source: str) -> None:
    """자체 제작 문제를 맞춘다. 이미 있는 문제는 번호와 풀이 기록을 그대로 두고 과목·정답·해설·모범답안만 고친다."""
    add_questions(con, jm_cd, items, source)
    con.executemany("UPDATE questions SET subject=?, answer=?, explanation=?, model=? WHERE jm_cd=? AND hash=? AND source=?",
                    [(q["subject"], q["answer"], q["explanation"], q["model"], jm_cd, question_hash(q["stem"], q["choices"]), source) for q in items])


# ---------- 기록 ----------

def history(con, jm_cd: str) -> dict[int, list[tuple[str, bool]]]:
    out: dict[int, list] = {}
    for r in con.execute(
            "SELECT a.question_id q, a.correct c, a.at FROM answers a JOIN questions q ON q.id=a.question_id "
            "WHERE q.jm_cd=? AND q.hidden=0 AND a.correct IS NOT NULL ORDER BY a.at, a.session_id", (jm_cd,)):
        out.setdefault(r["q"], []).append((r["at"][:10], bool(r["c"])))
    return out


def review_due(attempts: list[tuple[str, bool]]) -> date | None:
    """다시 풀 날짜. 틀린 적이 없거나 졸업했으면 None. 같은 날 여러 번 맞힌 것은 한 번으로 센다."""
    last_wrong = max((i for i, (_, ok) in enumerate(attempts) if not ok), default=None)
    if last_wrong is None:
        return None
    days = sorted({d for d, _ in attempts[last_wrong + 1:]} - {attempts[last_wrong][0]})
    if len(days) >= len(REVIEW_DAYS):
        return None
    base = days[-1] if days else attempts[last_wrong][0]
    return date.fromisoformat(base) + timedelta(days=REVIEW_DAYS[len(days)])


# ---------- 출제 ----------

def pick(con, jm_cd: str, mode: str, subject: str | None, count: int | dict[str, int], today: date, rng=random, drawing: str | None = None) -> list[int]:
    rows = con.execute("SELECT id, subject FROM questions WHERE jm_cd=? AND hidden=0", (jm_cd,)).fetchall()
    if subject:
        rows = [r for r in rows if r["subject"] == subject]
    elif drawing and mode != "review":   # 세 시간짜리 도면은 과목을 골랐을 때만 낸다
        rows = [r for r in rows if r["subject"] != drawing]
    past = history(con, jm_cd)
    if mode == "mock":
        by: dict[str, list[int]] = {}
        for r in rows:
            by.setdefault(r["subject"], []).append(r["id"])
        ids = []
        for s in subject_order(con, jm_cd, list(by)):
            n = count.get(s, 2) if isinstance(count, dict) else count   # 실기는 과목마다 문항 수가 다르다
            ids += rng.sample(by[s], min(n, len(by[s])))
        return ids
    if mode == "review":
        due = [(d, r["id"]) for r in rows if (d := review_due(past.get(r["id"], []))) and d <= today]
        return [i for _, i in sorted(due)][:count]
    # 연습: 안 푼 문제 먼저, 그다음 마지막에 틀린 문제, 그다음 오래전에 푼 문제
    def rank(i):
        h = past.get(i)
        return (0, "", rng.random()) if not h else (2 if h[-1][1] else 1, h[-1][0], rng.random())
    return sorted((r["id"] for r in rows), key=rank)[:count]


def subject_order(con, jm_cd: str, names: list[str]) -> list[str]:
    row = con.execute("SELECT subjects FROM my_exams WHERE jm_cd=?", (jm_cd,)).fetchone()
    want = json.loads(row["subjects"]) if row else []
    return [s for s in want if s in names] + sorted(s for s in names if s not in want)


# ---------- 채점 ----------

def grade(rows: list[tuple[str, bool]], floor: int | None, average: int = 60) -> dict:
    """(과목, 정답 여부) 목록 → 과목별 점수와 합격 여부. 평균은 과목 점수의 평균."""
    by: dict[str, list[bool]] = {}
    for s, ok in rows:
        by.setdefault(s, []).append(ok)
    subjects = [{"name": s, "right": sum(v), "total": len(v), "score": round(100 * sum(v) / len(v), 1),
                 "failed": floor is not None and 100 * sum(v) < floor * len(v)} for s, v in by.items()]
    raw = [100 * sum(v) / len(v) for v in by.values()]
    # 과락 기준이 없는 시험(기능사)은 전체 문항 기준으로 점수를 낸다
    score = (sum(raw) / len(raw) if floor is not None else 100 * sum(ok for _, ok in rows) / len(rows)) if rows else 0
    return {"subjects": subjects, "score": round(score, 1), "floor": floor, "average": average,
            "passed": bool(rows) and score >= average and not any(s["failed"] for s in subjects)}


# ---------- 계획 ----------

def make_plan(start: date, exam: date, subjects: list[str], daily: int) -> list[dict]:
    """시험 전날까지 날마다 할 일. 앞 60% 과목 학습, 다음 25% 오답·약점, 나머지 모의고사."""
    total = (exam - start).days
    if total <= 0:
        return []
    names = subjects or ["전체 범위"]
    learn = max(1, round(total * .6))
    review = max(0, round(total * .25))
    out = []
    for i in range(total):
        d = (start + timedelta(days=i)).isoformat()
        if i < learn:
            # 과목을 차례대로 이어서 배정. 날이 과목보다 적으면 하루에 여러 과목
            a = i * len(names) // learn
            b = max(a + 1, (i + 1) * len(names) // learn) if learn < len(names) else a + 1
            out.append({"day": d, "phase": "과목 학습", "subjects": names[a:b], "task": f"문제 {daily}개 풀기"})
        elif i < learn + review:
            out.append({"day": d, "phase": "오답과 약점", "subjects": [names[(i - learn) % len(names)]], "task": f"오답 복습 후 문제 {daily}개 풀기"})
        elif i == total - 1:
            out.append({"day": d, "phase": "마무리", "subjects": [], "task": "오답만 훑고 준비물 챙기기"})
        elif (i - learn - review) % 2 == 0:   # 실전은 모의고사로 시작하고 다음 날 복습
            out.append({"day": d, "phase": "실전", "subjects": [], "task": "모의고사 1회"})
        else:
            out.append({"day": d, "phase": "실전", "subjects": [], "task": "모의고사에서 틀린 문제 복습"})
    return out


def make_practical_plan(start: date, exam: date, subjects: list[str], daily: int, drawing: str) -> list[dict]:
    """실기 계획. 필답형 학습 사이에 도면을 사흘에 한 번, 약점 단계에서는 하루걸러 그린다."""
    total = (exam - start).days
    if total <= 0:
        return []
    names = [s for s in subjects if s != drawing] or ["전체 범위"]
    learn, review = max(1, round(total * .6)), max(0, round(total * .25))
    written = learn - learn // 3
    out, drawn = [], 0
    for i in range(total):
        phase, subs = "실전", []
        if i < learn and i % 3 == 2:
            drawn += 1
            phase, subs = "도면 연습", [drawing]
            task = "도면 기호와 평면도 연습" if drawn <= 2 else "도면 과제 1개를 3시간에 맞춰 그리기"
        elif i < learn:
            j = i - i // 3
            a = j * len(names) // written
            b = max(a + 1, (j + 1) * len(names) // written) if written < len(names) else a + 1
            phase, subs, task = "필답형 학습", names[a:b], f"문제 {daily}개 쓰고 채점하기"
        elif i < learn + review:
            n = i - learn
            phase = "오답과 약점"
            subs, task = ([drawing], "도면 과제 1개를 3시간에 맞춰 그리기") if n % 2 else ([names[n // 2 % len(names)]], f"오답 복습 후 문제 {daily}개 쓰기")
        elif i == total - 1:
            phase, task = "마무리", "공식과 오답만 훑고 제도 도구 챙기기"
        else:
            task = "틀린 문제 복습과 도면 고치기" if (i - learn - review) % 2 else "필답형 모의고사 1회와 도면 과제 1개"
        out.append({"day": (start + timedelta(days=i)).isoformat(), "phase": phase, "subjects": subs, "task": task})
    return out
