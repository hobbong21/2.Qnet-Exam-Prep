import pytest
from fastapi.testclient import TestClient

from app import config, main, qnet

HOW = """정보처리기사 취득방법
시험과목
- 필기 1. 소프트웨어설계 2. 소프트웨어개발 3. 데이터베이스구축 4. 프로그래밍언어활용 5. 정보시스템구축관리
- 실기 : 정보처리 실무
검정방법
- 필기 : 객관식 4지 택일형, 과목당 20문항(과목당 30분)
- 실기 : 필답형(2시간30분)
합격기준
- 필기 : 100점을 만점으로 하여 과목당 40점 이상, 전과목 평균 60점 이상."""

HOW_1370 = """조경기사 취득방법
시험과목
- 필기 1. 조경사 2. 조경계획 3. 조경설계 4. 조경식재 5. 조경시공구조학 6. 조경관리론
- 실기 : 조경설계 및 시공실무
검정방법
- 필기 : 객관식 4지 택일형, 과목당 20문항(과목당 30분)
- 실기 : 복합형
합격기준
- 필기 : 100점을 만점으로 하여 과목당 40점 이상, 전과목 평균 60점 이상."""


def fake_fetch(path, **params):
    """외부 API를 부르지 않는다."""
    if path.endswith("getJMList"):
        return [{"implplannm": "2099년 정기 기사 1회", "docregstartdt": "20990112", "docregenddt": "20990115",
                 "docexamstartdt": "20990130", "docexamenddt": "20990303", "docpassdt": "XXXXXXXX"}]
    if path.endswith("getFeeList"):
        return [{"contents": "필기: 19400, 실기: 22600"}]
    if "InformationTrade" in path:
        return [{"infogb": "취득방법", "contents": HOW_1370 if "1370" in map(str, params.values()) else HOW}]
    return []


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(qnet, "fetch", fake_fetch)
    monkeypatch.setattr(config, "GOOGLE_CLIENT_ID", "")
    with TestClient(main.app) as c:
        yield c
