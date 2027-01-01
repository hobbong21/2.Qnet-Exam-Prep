"""한국산업인력공단 공식 API: 종목 목록 · 시험 일정 · 수수료 · 종목 안내. Q-net 화면은 긁지 않는다."""
import html
import json
import re
import threading
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

import httpx

from . import config, db


class QnetError(Exception):
    pass


def parse_items(xml: bytes) -> list[dict]:
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        raise QnetError("Q-net 응답을 읽지 못했습니다") from e
    if (root.findtext(".//resultCode") or "").strip() != "00":
        raise QnetError("Q-net API가 오류를 돌려주었습니다")
    return [{c.tag.lower(): (c.text or "").strip() for c in item} for item in root.iter("item")]


def fetch(path: str, **params) -> list[dict]:
    try:
        r = httpx.get(config.API_BASE + path, params=params, timeout=15)
        r.raise_for_status()
    except httpx.HTTPError as e:
        raise QnetError("Q-net API에 연결하지 못했습니다") from e
    return parse_items(r.content)


def load_quals(items: list[dict]) -> int:
    rows = []
    for i in items:
        grade = i["seriesnm"]
        # API는 산업기사와 서비스 분야 종목까지 모두 '기사' 계열로 준다
        if grade == "기사" and "산업기사" in i["jmfldnm"]:
            grade = "산업기사"
        elif grade == "기사" and "기사" not in i["jmfldnm"]:
            grade = "서비스"
        rows.append((i["jmcd"], i["jmfldnm"], grade, i["qualgbnm"], i["seriescd"],
                     i.get("obligfldnm", ""), i.get("mdobligfldnm", "")))
    with db.connect() as con:
        con.executemany(
            "INSERT INTO quals VALUES (?,?,?,?,?,?,?) ON CONFLICT(jm_cd) DO UPDATE SET name=excluded.name, "
            "grade=excluded.grade, kind=excluded.kind, series_cd=excluded.series_cd, field=excluded.field, "
            "subfield=excluded.subfield", rows)
    return len(rows)


# ---------- 일정 ----------

def iso(v: str | None) -> str | None:
    """20260130 → 2026-01-30. XXXXXXXX 나 빈 값은 None."""
    try:
        return datetime.strptime(v or "", "%Y%m%d").date().isoformat()
    except ValueError:
        return None


def _event(stage: str, kind: str, start: str | None, end: str | None = None) -> dict | None:
    s, e = iso(start), iso(end)
    if not (s or e):
        return None
    return {"stage": stage, "kind": kind, "start": s or e, "end": e or s}


def technical_rounds(items: list[dict], second: str = "실기") -> list[dict]:
    out = []
    for i in items:
        ev = [
            _event("필기", "접수", i.get("docregstartdt"), i.get("docregenddt")),
            _event("필기", "시험", i.get("docexamstartdt"), i.get("docexamenddt")),
            _event("필기", "발표", i.get("docpassdt")),
            _event(second, "접수", i.get("pracregstartdt"), i.get("pracregenddt")),
            _event(second, "시험", i.get("pracexamstartdt"), i.get("pracexamenddt")),
            _event(second, "발표", i.get("pracpassstartdt")),
        ]
        out.append({"name": i.get("implplannm", ""), "events": [e for e in ev if e]})
    return _sorted(out)


def professional_rounds(items: list[dict]) -> list[dict]:
    out = []
    for i in items:
        name = i.get("description", "")
        stage = name.split()[-1] if name.split() else "시험"
        ev = [
            _event(stage, "접수", i.get("examregstartdt"), i.get("examregenddt")),
            _event(stage, "빈자리 접수", i.get("specexamregstartdt"), i.get("specexamregenddt")),
            _event(stage, "시험", i.get("examstartdt"), i.get("examenddt")),
            _event(stage, "발표", i.get("passstartdt")),
        ]
        out.append({"name": name, "events": [e for e in ev if e]})
    return _sorted(out)


def _sorted(rounds: list[dict]) -> list[dict]:
    rounds = [r for r in rounds if r["events"]]
    return sorted(rounds, key=lambda r: (min(e["start"] for e in r["events"]), r["name"]))


# ---------- 종목 안내 ----------

def to_text(raw: str) -> str:
    """안내 본문(HTML·이중 이스케이프 섞임)을 글로 바꾼다."""
    t = html.unescape(html.unescape(raw))
    t = re.sub(r"(?is)<(style|script|title)\b.*?</\1>", "", t)
    t = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h\d)>", "\n", t)
    t = re.sub(r"(?s)</?[a-zA-Z!][^<>]*>", " ", t)
    t = re.sub(r"(?m)^\s*(BODY|P|LI|UL|OL|TD|TABLE)\s*\{[^}]*\}", "", t)
    t = re.sub(r"[ \t\xa0]+", " ", t.replace("\r", "\n"))
    return re.sub(r"\s*\n\s*", "\n", t).strip()


def _minutes(t: str) -> int | None:
    m = re.search(r"(\d+)\s*시간\s*(?:(\d+)\s*분)?", t)
    if m:
        return int(m[1]) * 60 + int(m[2] or 0)
    m = re.search(r"(\d+)\s*분", t)
    return int(m[1]) if m else None


def parse_written(text: str) -> dict:
    """취득방법 글에서 필기 과목·문항 수·시간·합격기준을 뽑는다. 못 찾은 값은 비워 둔다."""
    out = {"subjects": [], "per_subject": None, "total": None, "minutes": None, "minutes_per_subject": None,
           "subject_floor": None, "average": 60}
    flat = re.sub(r"\s+", " ", text)
    m = re.search(r"시험\s*과목.*?필기(?:시험)?\s*:?\s*(.+?)\s*(?:[-–○ㆍ·]?\s*실기|[-–]?\s*면접|(?:\d+\.|[①-⑨])?\s*검정\s*방법)", flat)
    if m:
        body = re.sub(r"^\(\d+\s*과목\)\s*", "", m[1])
        if re.search(r"\d+\s*\.", body):
            parts = re.split(r"\s*,?\s*\d+\s*\.\s*", body)
        else:
            parts = re.split(r"\s*[,，]\s*(?![^()]*\))", body)   # 괄호 안 쉼표는 나누지 않는다
        names = [re.sub(r"^[-:\s]+|[-:;,\s]+$", "", p) for p in parts]
        names = [n for n in (re.sub(r"\s*(등에 관한 사항|에 관한 사항)$", "", n) for n in names) if n]
        if names and all(len(n) <= 40 for n in names):
            out["subjects"] = names
    m = re.search(r"검정\s*방법.*?필기(?:시험)?\s*:?\s*(.+?)\s*(?:[-–]?\s*실기|[-–]?\s*면접|합격\s*기준|$)", flat)
    if m and "객관식" in m[1]:
        b = m[1]
        if n := re.search(r"과목\s*당\s*(\d+)\s*문", b):
            out["per_subject"] = int(n[1])
        elif n := re.search(r"(\d+)\s*문[항제]", b):
            out["total"] = int(n[1])
        if n := re.search(r"과목\s*당\s*((?:\d+\s*시간\s*)?(?:\d+\s*분)?)(?!\s*\d*\s*문)", b.split("문항")[-1]):
            out["minutes_per_subject"] = _minutes(n[1])
        if not out["minutes_per_subject"]:
            out["minutes"] = _minutes(b)
    # '과목당 60문항'은 기능사의 전체 문항 수, 과목당 시간이 적힌 '20문항'은 과목당 문항 수를 뜻한다
    if (out["per_subject"] or 0) >= 40:
        out["total"], out["per_subject"] = out["per_subject"], None
        out["minutes"], out["minutes_per_subject"] = out["minutes"] or out["minutes_per_subject"], None
    elif out["total"] and out["total"] <= 25 and out["minutes_per_subject"]:
        out["per_subject"], out["total"] = out["total"], None
    if re.search(r"(과목\s*당|매\s*과목|각\s*과목)\s*40\s*점", flat):
        out["subject_floor"] = 40
    return out


def criteria(jm_cd: str, day: date) -> dict | None:
    """안내 글보다 출제기준이 먼저 바뀐 종목. 공단 출제기준 원문에서 옮긴 값이고 적용기간 안에서만 쓴다."""
    c = json.loads((config.SEEDS_DIR / "criteria.json").read_text(encoding="utf-8")).get(jm_cd)
    return c if c and c["from"] <= day.isoformat() <= c["to"] else None


def practical(jm_cd: str, day: date) -> dict | None:
    """실기 구성(필답형 과목 묶음 · 시간 · 배점). 공단 출제기준과 안내 글에서 옮겼고, 문항 수는 이 앱이 정했다."""
    c = json.loads((config.SEEDS_DIR / "practical.json").read_text(encoding="utf-8")).get(jm_cd)
    return c if c and c["from"] <= day.isoformat() <= c["to"] else None


# ---------- 보관 ----------

def cached(jm_cd: str, part: str, load, refresh: bool = False) -> dict:
    """24시간 안에 받은 것은 그대로, 아니면 새로 받는다. 연결이 안 되면 예전 것을 stale 로 돌려준다."""
    with db.connect() as con:
        row = con.execute("SELECT data, fetched_at FROM qual_cache WHERE jm_cd=? AND part=?", (jm_cd, part)).fetchone()
    now = datetime.now()
    if row and not refresh and now - datetime.fromisoformat(row["fetched_at"]) < timedelta(hours=config.CACHE_HOURS):
        return {"data": json.loads(row["data"]), "fetched_at": row["fetched_at"], "stale": False}
    try:
        data = load()
    except QnetError as e:
        if row:
            return {"data": json.loads(row["data"]), "fetched_at": row["fetched_at"], "stale": True}
        return {"data": None, "fetched_at": None, "stale": True, "error": str(e)}
    at = now.isoformat(timespec="seconds")
    with db.connect() as con:
        con.execute("INSERT OR REPLACE INTO qual_cache VALUES (?,?,?,?)", (jm_cd, part, json.dumps(data, ensure_ascii=False), at))
    return {"data": data, "fetched_at": at, "stale": False}


def load_schedule(qual: dict) -> list[dict]:
    if qual["kind"] == "국가전문자격":
        return professional_rounds(fetch("InquiryTestDatesNationalProfessionalQualificationSVC/getList", seriesCd=qual["series_cd"]))
    return technical_rounds(fetch("InquiryTestInformationNTQSVC/getJMList", jmCd=qual["jm_cd"]),
                            "면접" if qual["grade"] == "기술사" else "실기")


def schedule(qual: dict, refresh: bool = False) -> dict:
    return cached(qual["jm_cd"], "schedule", lambda: load_schedule(qual), refresh)


# ---------- 전체 일정 (달력) ----------

SYNC = {"running": False, "done": 0, "total": 0, "failed": 0}
_sync_lock = threading.Lock()


def sync_due(everything: bool = False) -> list[list[dict]]:
    """일정을 새로 받을 종목 묶음. 전문자격은 같은 계열끼리 일정이 같아 한 번만 묻는다."""
    limit = (datetime.now() - timedelta(days=config.CALENDAR_DAYS)).isoformat(timespec="seconds")
    with db.connect() as con:
        rows = [dict(r) for r in con.execute(
            "SELECT q.*, c.fetched_at FROM quals q LEFT JOIN qual_cache c ON c.jm_cd=q.jm_cd AND c.part='schedule' ORDER BY q.jm_cd")]
    groups: dict = {}
    for q in rows:
        groups.setdefault(q["series_cd"] if q["kind"] == "국가전문자격" else "T" + q["jm_cd"], []).append(q)
    return [g for g in groups.values() if everything or any((q["fetched_at"] or "") < limit for q in g)]


def start_sync(everything: bool = False) -> threading.Thread | None:
    """뒤에서 받기 시작한다. 이미 받고 있거나 받을 것이 없으면 아무 일도 하지 않는다."""
    with _sync_lock:
        groups = [] if SYNC["running"] else sync_due(everything)
        if not groups:
            return None
        SYNC.update(running=True, done=0, total=len(groups), failed=0)
    t = threading.Thread(target=_sync, args=(groups,), daemon=True)
    t.start()
    return t


def _sync(groups: list[list[dict]]):
    def one(group):
        ok = False
        try:
            got = cached(group[0]["jm_cd"], "schedule", lambda: load_schedule(group[0]), refresh=True)
            ok = not got["stale"]
            if ok and len(group) > 1:
                data = json.dumps(got["data"], ensure_ascii=False)
                with db.connect() as con:
                    con.executemany("INSERT OR REPLACE INTO qual_cache VALUES (?,'schedule',?,?)",
                                    [(q["jm_cd"], data, got["fetched_at"]) for q in group[1:]])
        finally:
            with _sync_lock:
                SYNC["done"] += 1
                SYNC["failed"] += not ok
    try:
        with ThreadPoolExecutor(6) as pool:   # 공공 서버에 무리를 주지 않게 여섯 개씩
            for f in [pool.submit(one, g) for g in groups]:
                f.exception()
    finally:
        with _sync_lock:
            SYNC["running"] = False


def round_label(qual: dict, name: str) -> str:
    """'2027년 정기 기사 1회' → '기사·산업기사 1회', 변리사의 '2027년도 64회 1차' → '변리사 64회'"""
    name = re.sub(r"^\d{4}년도?\s*", "", name)
    if qual["kind"] == "국가전문자격":
        return f"{qual['grade']} {re.sub(r'(회)\s+\S+$', r'\1', name)}"
    return re.sub(r"^정기\s*", "", re.sub(r"(?<!산업)기사(?= \d+회)", "기사·산업기사", name))   # 두 등급이 한 회차로 시행된다


def calendar() -> dict:
    """받아 둔 모든 종목의 일정. 회차와 날짜가 같은 종목은 한 줄로 묶는다."""
    with db.connect() as con:
        rows = [dict(r) for r in con.execute(
            "SELECT q.*, c.data, c.fetched_at FROM quals q LEFT JOIN qual_cache c ON c.jm_cd=q.jm_cd AND c.part='schedule' ORDER BY q.name")]
    events, names, empty, waiting = {}, {}, [], []
    for q in rows:
        names[q["jm_cd"]] = {"name": q["name"], "grade": "전문자격" if q["kind"] == "국가전문자격" else q["grade"]}
        rounds = json.loads(q["data"]) if q["data"] else None
        if not rounds:
            (waiting if rounds is None else empty).append(q["jm_cd"])
            continue
        for r in rounds:
            label = round_label(q, r["name"])
            for e in r["events"]:
                key = (e["start"], e["end"], e["stage"], e["kind"], label)
                codes = events.setdefault(key, [])
                if q["jm_cd"] not in codes:
                    codes.append(q["jm_cd"])
    return {"events": [dict(zip(("start", "end", "stage", "kind", "round"), k), codes=v) for k, v in sorted(events.items())],
            "quals": names, "empty": empty, "waiting": waiting,
            "oldest": min((q["fetched_at"] for q in rows if q["fetched_at"]), default=None)}


def info(qual: dict, refresh: bool = False) -> dict:
    def load():
        sections = [{"title": i.get("infogb", ""), "text": to_text(i.get("contents", ""))}
                    for i in fetch("InquiryInformationTradeNTQSVC/getList", jmCd=qual["jm_cd"])]
        fee = ""
        if qual["kind"] == "국가기술자격":
            fee = next((i.get("contents", "") for i in fetch("InquiryTestInformationNTQSVC/getFeeList", jmCd=qual["jm_cd"])), "")
        return {"sections": [s for s in sections if s["text"]], "fee": to_text(fee)}
    got = cached(qual["jm_cd"], "info", load, refresh)
    how = next((s["text"] for s in (got["data"] or {}).get("sections", []) if s["title"] == "취득방법"), "")
    got["written"] = parse_written(how)
    got["criteria"] = criteria(qual["jm_cd"], date.today())
    if c := got["criteria"]:
        got["written"].update({k: c[k] for k in ("subjects", "per_subject", "minutes_per_subject")}, total=None, minutes=None)
    return got
