import pytest

from app import qnet
from .conftest import HOW


def test_written_technician():
    w = qnet.parse_written(HOW)
    assert w["subjects"] == ["소프트웨어설계", "소프트웨어개발", "데이터베이스구축", "프로그래밍언어활용", "정보시스템구축관리"]
    assert (w["per_subject"], w["minutes_per_subject"], w["subject_floor"]) == (20, 30, 40)


def test_written_craftsman():
    w = qnet.parse_written("1. 시 행 처 : 공단\n2. 시험과목\n- 필기 : 한식 재료관리, 음식조리 및 위생관리\n- 실기 : 조리작업\n"
                           "3. 검정방법\n- 필기 : 객관식 4지 택일형, 60문항(60분)\n- 실기 : 작업형(70분 정도)\n4. 합격기준\n- 필기 : 100점 만점 60점 이상")
    assert w["subjects"] == ["한식 재료관리", "음식조리 및 위생관리"]
    assert (w["total"], w["minutes"], w["subject_floor"]) == (60, 60, None)


def test_written_unknown_is_empty():
    assert qnet.parse_written("원서접수방법: 큐넷")["subjects"] == []


def test_dates_and_masked_values():
    assert qnet.iso("20260130") == "2026-01-30"
    assert qnet.iso("XXXXXXXX") is None and qnet.iso("") is None


def test_error_response():
    with pytest.raises(qnet.QnetError):
        qnet.parse_items(b"<r><header><resultCode>99</resultCode></header></r>")
    with pytest.raises(qnet.QnetError):
        qnet.parse_items(b"not xml")


def test_to_text_strips_markup():
    assert qnet.to_text("&lt;style&gt;P {a:b}&lt;/style&gt;&lt;p&gt;가&amp;nbsp;나&lt;/p&gt;&lt;script&gt;x&lt;/script&gt;다") == "가 나\n다"
    assert "<실기시험 출제 경향>" in qnet.to_text("&lt;실기시험 출제 경향&gt;")


def test_stale_cache_on_failure(client, monkeypatch):
    q = client.get("/api/quals/1320").json()
    assert q["schedule"]["stale"] is False

    def down(*a, **k):
        raise qnet.QnetError("끊김")
    monkeypatch.setattr(qnet, "fetch", down)
    s = client.get("/api/quals/1320?refresh=true").json()["schedule"]
    assert s["stale"] is True and s["data"]
    s = client.get("/api/quals/1150").json()["schedule"]
    assert s["data"] is None and s["error"] == "끊김"


def test_written_odd_notations():
    base = "시험과목 - 필기 : {} - 실기 : 실무 검정방법 - 필기 : 객관식 4지 택일형, {} - 실기 : 작업형 합격기준 - 필기 : 60점"
    w = qnet.parse_written(base.format("(3과목) 1. 기획 2. 설계", "과목당 60문항(60분)"))
    assert w["subjects"] == ["기획", "설계"] and (w["total"], w["per_subject"], w["minutes"]) == (60, None, 60)
    w = qnet.parse_written(base.format("네일미용관리(위생, 피부) 등에 관한 사항, 화장품", "20문항(과목당 30분)"))
    assert w["subjects"] == ["네일미용관리(위생, 피부)", "화장품"] and (w["per_subject"], w["total"]) == (20, None)


def test_criteria_only_in_period():
    from datetime import date
    assert qnet.criteria("1320", date(2026, 12, 31)) is None
    assert len(qnet.criteria("1320", date(2027, 1, 1))["subjects"]) == 4
    assert qnet.criteria("1320", date(2030, 1, 1)) is None
    assert qnet.criteria("1150", date(2027, 1, 1)) is None
