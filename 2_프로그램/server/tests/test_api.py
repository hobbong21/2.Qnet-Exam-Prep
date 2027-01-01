import re


def put(c, **kw):
    return c.put("/api/exams/1320", json={"exam_date": "2099-01-30", **kw})


def test_catalog(client):
    r = client.get("/api/quals", params={"q": "정보처리"}).json()
    assert {"정보처리기사", "정보처리산업기사"} <= {i["name"] for i in r["items"]}
    assert client.get("/api/quals").json()["total"] == 613
    r = client.get("/api/quals", params={"grade": "산업기사", "size": 100}).json()
    assert r["total"] == 117
    assert client.get("/api/quals", params={"grade": "전문자격"}).json()["total"] == 100
    assert client.get("/api/quals/0000").status_code == 404


def test_exam_and_plan(client):
    e = put(client).json()
    assert e["subjects"] == ["소프트웨어 개발", "데이터베이스 구축", "프로그래밍 언어 활용", "정보시스템 구축관리"]
    o = client.get("/api/exams/1320/overview").json()
    assert o["questions"] == 400 and o["plan"][0]["day"] == o["today"] and o["upcoming"][0]["kind"] == "접수"
    client.post("/api/exams/1320/plan-done", json={"day": o["today"], "done": True})
    assert client.get("/api/exams/1320/overview").json()["plan"][0]["done"]
    client.delete("/api/exams/1320")
    assert client.get("/api/exams").json() == []


def test_practice_hides_answer_until_solved(client):
    put(client)
    sid = client.post("/api/sessions", json={"jm_cd": "1320", "mode": "practice", "subject": "소프트웨어 개발", "count": 5}).json()["id"]
    s = client.get(f"/api/sessions/{sid}").json()
    assert len(s["questions"]) == 5 and "answer" not in s["questions"][0]
    qid = s["questions"][0]["id"]
    a = client.post(f"/api/sessions/{sid}/answer", json={"question_id": qid, "chosen": 1}).json()
    again = client.post(f"/api/sessions/{sid}/answer", json={"question_id": qid, "chosen": a["answer"]}).json()
    assert again["chosen"] == 1   # 연습에서는 답을 바꿀 수 없다
    assert client.post(f"/api/sessions/{sid}/answer", json={"question_id": 99999, "chosen": 1}).status_code == 404
    r = client.post(f"/api/sessions/{sid}/finish").json()
    assert r["total"] == 1


def test_mock(client):
    put(client)
    sid = client.post("/api/sessions", json={"jm_cd": "1320", "mode": "mock"}).json()["id"]
    s = client.get(f"/api/sessions/{sid}").json()
    assert len(s["questions"]) == 80 and s["minutes"] == 120
    assert [q["subject"] for q in s["questions"]][::20] == client.get("/api/exams").json()[0]["subjects"]
    q = s["questions"][0]
    r = client.post(f"/api/sessions/{sid}/answer", json={"question_id": q["id"], "chosen": 1}).json()
    assert r == {"saved": True}
    assert "answer" not in client.get(f"/api/sessions/{sid}").json()["questions"][0]
    assert client.get("/api/exams/1320/overview").json()["open_mock"] == sid
    from app import db
    with db.connect() as con:
        right = dict(con.execute("SELECT id, answer FROM questions").fetchall())
    for x in s["questions"]:
        client.post(f"/api/sessions/{sid}/answer", json={"question_id": x["id"], "chosen": right[x["id"]]})
    r = client.post(f"/api/sessions/{sid}/finish").json()
    assert r["score"] == 100 and r["passed"] and r["floor"] == 40
    assert client.post(f"/api/sessions/{sid}/finish").json() == r
    assert client.post(f"/api/sessions/{sid}/answer", json={"question_id": q["id"], "chosen": 1}).status_code == 409
    assert "answer" in client.get(f"/api/sessions/{sid}").json()["questions"][0]


def test_import_and_hide(client):
    body = {"text": "과목,문제,보기1,보기2,정답\n가,나,A,B,1", "dry_run": True}
    assert client.post("/api/bank/1150/import", json=body).json()["added"] == 0
    body["dry_run"] = False
    assert client.post("/api/bank/1150/import", json=body).json()["added"] == 1
    assert client.post("/api/bank/1150/import", json=body).json()["added"] == 0   # 같은 문제는 한 번만
    item = client.get("/api/bank/1150").json()["items"][0]
    client.delete(f"/api/questions/{item['id']}")
    assert client.get("/api/bank/1150").json()["total"] == 0
    assert client.post("/api/sessions", json={"jm_cd": "1150", "mode": "practice"}).status_code == 409


def test_index_assets_exist(client):
    page = client.get("/")
    assert page.status_code == 200
    for path in re.findall(r'(?:src|href)="(/static/[^"]+)"', page.text):
        assert client.get(path).status_code == 200, path


def test_seed_sync_keeps_record(client):
    """과목 이름이 바뀌어도 문제 번호와 풀이 기록은 남는다."""
    from app import db, main
    with db.connect() as con:
        before = [tuple(r) for r in con.execute("SELECT id, subject, answer FROM questions ORDER BY id")]
        con.execute("UPDATE questions SET subject='소프트웨어설계'")
    main.startup()
    with db.connect() as con:
        assert [tuple(r) for r in con.execute("SELECT id, subject, answer FROM questions ORDER BY id")] == before


def test_seed_questions_are_complete(client):
    from app import db
    with db.connect() as con:
        rows = con.execute("SELECT subject, choices, explanation FROM questions WHERE jm_cd='1320'").fetchall()
    import json
    from collections import Counter
    assert set(Counter(r["subject"] for r in rows).values()) == {100}
    assert all(len(set(json.loads(r["choices"]))) == 4 and r["explanation"] for r in rows)


def test_landscape_seed(client):
    import json
    from collections import Counter
    from app import db
    e = client.put("/api/exams/1370", json={"exam_date": "2099-01-30"}).json()
    assert e["subjects"] == ["조경사", "조경계획", "조경설계", "조경식재", "조경시공구조학", "조경관리론"]
    with db.connect() as con:
        rows = con.execute("SELECT subject, choices, explanation FROM questions WHERE jm_cd='1370'").fetchall()
    assert Counter(r["subject"] for r in rows) == {s: 100 for s in e["subjects"]}
    assert all(len(set(json.loads(r["choices"]))) == 4 and r["explanation"] for r in rows)
    sid = client.post("/api/sessions", json={"jm_cd": "1370", "mode": "mock"}).json()["id"]
    s = client.get(f"/api/sessions/{sid}").json()
    assert len(s["questions"]) == 120 and s["minutes"] == 180


def test_practical(client):
    url = "/api/exams/1370P"
    assert client.put("/api/exams/1320", json={"stage": "실기"}).status_code == 422
    assert client.put("/api/exams/9999P", json={}).status_code == 404
    client.put("/api/exams/1370", json={"exam_date": "2099-02-12"})
    e = client.put(url, json={"exam_date": "2099-04-17", "daily": 10}).json()
    assert e["stage"] == "실기" and e["plan_start"] == "2099-02-13" and e["subjects"][-1] == "작업형 도면"
    assert [x["name"] for x in client.get("/api/exams").json()] == ["조경기사", "조경기사 실기"]
    o = client.get(url + "/overview").json()
    assert len(o["plan"]) == 63 and o["plan"][0]["day"] == "2099-02-13"
    assert {s for d in o["plan"] for s in d["subjects"]} == set(e["subjects"])
    assert client.put(url, json={"exam_date": "2099-04-17", "plan_start": "2099-03-01"}).json()["plan_start"] == "2099-03-01"

    # 필답형 모의고사: 도면을 빼고 6과목 × 2문항, 90분, 40점
    s = client.post("/api/sessions", json={"jm_cd": "1370P", "mode": "mock"}).json()
    s = client.get(f"/api/sessions/{s['id']}").json()
    assert len(s["questions"]) == 12 and s["minutes"] == 90
    assert all(q["model"] and q["subject"] != "작업형 도면" for q in s["questions"])
    for q in s["questions"][:9]:
        client.post(f"/api/sessions/{s['id']}/answer", json={"question_id": q["id"], "chosen": 1})
    client.post(f"/api/sessions/{s['id']}/finish")
    r = client.get(f"/api/sessions/{s['id']}").json()["result"]
    assert (r["points"], r["full"]) == (30, 40)

    # 도면은 과목을 골랐을 때 한 과제씩 3시간
    s = client.post("/api/sessions", json={"jm_cd": "1370P", "mode": "practice", "subject": "작업형 도면", "count": 10}).json()
    s = client.get(f"/api/sessions/{s['id']}").json()
    assert len(s["questions"]) == 1 and s["minutes"] == 180
    # 필기 기록과 섞이지 않는다
    assert client.get("/api/exams/1370/overview").json()["exam"]["exam_date"] == "2099-02-12"


def test_practical_without_drawing(client):
    """정보처리기사 실기: 도면 없이 20문항 150분 100점."""
    e = client.put("/api/exams/1320P", json={"exam_date": "2099-07-10", "daily": 5}).json()
    o = client.get("/api/exams/1320P/overview").json()
    assert {s for d in o["plan"] for s in d["subjects"]} == set(e["subjects"]) and len(e["subjects"]) == 8
    assert not any("도면" in d["task"] for d in o["plan"])
    s = client.post("/api/sessions", json={"jm_cd": "1320P", "mode": "mock"}).json()
    s = client.get(f"/api/sessions/{s['id']}").json()
    assert len(s["questions"]) == 20 and s["minutes"] == 150
    assert sum(q["subject"] == "SQL과 데이터베이스" for q in s["questions"]) == 4
    for q in s["questions"][:13]:
        client.post(f"/api/sessions/{s['id']}/answer", json={"question_id": q["id"], "chosen": 1})
    client.post(f"/api/sessions/{s['id']}/finish")
    r = client.get(f"/api/sessions/{s['id']}").json()["result"]
    assert (r["points"], r["full"], r["passed"]) == (65, 100, True)


def test_old_db_moves(tmp_path, monkeypatch):
    """실기를 나누기 전에 만든 DB를 열면 내 시험과 문제가 그대로 옮겨진다."""
    import sqlite3
    from app import config, db
    p = tmp_path / "old.db"
    con = sqlite3.connect(p)
    con.executescript("""CREATE TABLE quals (jm_cd TEXT PRIMARY KEY, name TEXT, grade TEXT, kind TEXT, series_cd TEXT, field TEXT, subfield TEXT);
        CREATE TABLE my_exams (jm_cd TEXT PRIMARY KEY REFERENCES quals(jm_cd), stage TEXT, exam_date TEXT, daily INTEGER, subjects TEXT, plan_start TEXT, created_at TEXT);
        CREATE TABLE questions (id INTEGER PRIMARY KEY, jm_cd TEXT, subject TEXT, stem TEXT, choices TEXT, answer INTEGER, explanation TEXT, source TEXT, hash TEXT, hidden INTEGER, UNIQUE (jm_cd, hash));
        INSERT INTO quals (jm_cd) VALUES ('1370');
        INSERT INTO my_exams VALUES ('1370','필기','2099-02-12',25,'[]','2099-01-01','x');
        INSERT INTO questions VALUES (7,'1370','a','b','[]',1,'','','h',0);""")
    con.close()
    monkeypatch.setattr(config, "DB_PATH", p)
    db.init()
    db.init()
    with db.connect() as c:
        assert tuple(c.execute("SELECT jm_cd, exam_date, daily FROM my_exams").fetchone()) == ("1370", "2099-02-12", 25)
        assert tuple(c.execute("SELECT id, model FROM questions").fetchone()) == (7, "")
        c.execute("INSERT INTO my_exams VALUES ('1370P','실기',NULL,10,'[]','2099-01-01','x')")
        assert not c.execute("SELECT 1 FROM sqlite_master WHERE name='my_exams_old'").fetchone()
