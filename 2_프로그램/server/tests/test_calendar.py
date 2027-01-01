import pytest

from app import qnet
from .conftest import fake_fetch


@pytest.fixture
def calls(client, monkeypatch):
    seen = []

    def fetch(path, **params):
        seen.append((path, params))
        if path.endswith("QualificationSVC/getList") and params["seriesCd"] == "31":
            return [{"description": "2099년도 15회 2차", "examregstartdt": "20990801", "examregenddt": "20990805",
                     "examstartdt": "20991001", "examenddt": "20991001"}]
        if params.get("jmCd") == "1150":
            raise qnet.QnetError("끊김")
        return fake_fetch(path, **params)
    monkeypatch.setattr(qnet, "fetch", fetch)
    return seen


def test_sync_covers_every_qual(client, calls):
    before = client.get("/api/calendar").json()
    assert before["events"] == [] and len(before["waiting"]) == len(before["quals"]) > 600
    qnet.start_sync().join()
    d = client.get("/api/calendar").json()
    listed = {c for e in d["events"] for c in e["codes"]}
    assert listed | set(d["empty"]) | set(d["waiting"]) == set(d["quals"])   # 빠진 종목이 없다
    assert d["waiting"] == ["1150"] and d["sync"]["failed"] == 1 and not d["sync"]["running"]
    test = next(e for e in d["events"] if (e["stage"], e["kind"]) == ("필기", "시험"))
    assert test["round"] == "기사·산업기사 1회" and (test["start"], test["end"]) == ("2099-01-30", "2099-03-03")
    # 전문자격은 계열마다 한 번만 묻고 같은 계열 종목에 함께 넣는다
    assert sum(p.get("seriesCd") == "31" for _, p in calls) == 1
    admin = next(e for e in d["events"] if e["round"] == "행정사 15회" and e["kind"] == "시험")
    assert admin["stage"] == "2차" and len(admin["codes"]) == 3


def test_sync_only_asks_what_is_old(client, calls):
    qnet.start_sync().join()
    calls.clear()
    qnet.start_sync().join()
    assert [p for _, p in calls] == [{"jmCd": "1150"}]


def test_round_label():
    tech, pro = {"kind": "국가기술자격", "grade": "기사"}, {"kind": "국가전문자격", "grade": "변리사"}
    assert qnet.round_label(tech, "2027년 정기 기사 1회") == "기사·산업기사 1회"
    assert qnet.round_label(tech, "2027년 상시 기능사 3회") == "상시 기능사 3회"
    assert qnet.round_label(pro, "2027년도 64회 1차") == "변리사 64회"
