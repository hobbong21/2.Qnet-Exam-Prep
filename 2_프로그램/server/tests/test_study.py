from datetime import date, timedelta

from app import study


def test_import_formats():
    head = "과목,문제,보기1,보기2,정답,해설\n"
    good, bad = study.parse_questions(head + '가,"쉼표, 있음",A,B,②,이유\n가,보기 없음,A,,1,\n가,정답 틀림,A,B,3,')
    assert good[0]["stem"] == "쉼표, 있음" and good[0]["answer"] == 2
    assert [b["line"] for b in bad] == [3, 4]
    tab, _ = study.parse_questions(head.replace(",", "\t") + "가\t문제\tA\tB\t1\t")
    assert tab[0]["choices"] == ["A", "B"]
    js, _ = study.parse_questions('[{"과목":"가","문제":"나","보기":["A","B","C"],"정답":3}]')
    assert js[0]["answer"] == 3


def test_import_bad_input():
    assert study.parse_questions("")[1]
    assert "정답" in study.parse_questions("과목,문제\n가,나")[1][0]["reason"]
    assert study.parse_questions("[{")[1]


def test_review_interval():
    assert study.review_due([("2026-01-01", True)]) is None
    assert study.review_due([("2026-01-01", False)]) == date(2026, 1, 2)
    # 같은 날 다시 맞힌 것은 간격을 늘리지 않는다
    assert study.review_due([("2026-01-01", False), ("2026-01-01", True)]) == date(2026, 1, 2)
    h = [("2026-01-01", False), ("2026-01-02", True)]
    assert study.review_due(h) == date(2026, 1, 5)
    assert study.review_due(h + [("2026-01-05", True), ("2026-01-12", True)]) is None
    assert study.review_due(h + [("2026-01-05", False)]) == date(2026, 1, 6)


def test_grade_floor():
    rows = [("가", True)] * 10 + [("나", True)] * 3 + [("나", False)] * 7
    r = study.grade(rows, 40)
    assert r["score"] == 65 and not r["passed"] and r["subjects"][1]["failed"]
    assert study.grade(rows, None)["passed"]
    assert not study.grade([], 40)["passed"]


def test_plan_covers_every_day_and_subject():
    s = date(2026, 1, 1)
    for days in (1, 2, 3, 7, 30, 100):
        plan = study.make_plan(s, s + timedelta(days=days), list("가나다라마"), 20)
        assert len(plan) == days and plan[-1]["day"] == (s + timedelta(days=days - 1)).isoformat()
        assert {x for p in plan if p["phase"] == "과목 학습" for x in p["subjects"]} == set("가나다라마")
    assert study.make_plan(s, s, ["가"], 20) == []


def test_mock_comes_before_its_review():
    s = date(2026, 1, 1)
    for days in range(1, 121):
        tasks = [p["task"] for p in study.make_plan(s, s + timedelta(days=days), ["가", "나"], 20) if p["phase"] == "실전"]
        assert tasks == ["모의고사 1회" if n % 2 == 0 else "모의고사에서 틀린 문제 복습" for n in range(len(tasks))]
