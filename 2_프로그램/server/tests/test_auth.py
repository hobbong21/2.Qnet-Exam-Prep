import base64
import json
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from app import auth, config


@pytest.fixture
def google(client, monkeypatch):
    """구글 서버를 흉내 낸다. claims 를 바꿔 잘못된 응답을 만든다."""
    for k, v in {"GOOGLE_CLIENT_ID": "cid", "GOOGLE_CLIENT_SECRET": "sec", "BASE_URL": "http://testserver", "LOGIN_EMAILS": set()}.items():
        monkeypatch.setattr(config, k, v)
    claims, sent = {}, {}

    def post(url, data, **_):
        sent.update(data)
        body = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
        return httpx.Response(200, json={"id_token": f"h.{body}.s"}, request=httpx.Request("POST", url))
    monkeypatch.setattr(auth.httpx, "post", post)

    def start():
        r = client.get("/api/auth/google", follow_redirects=False)
        q = {k: v[0] for k, v in parse_qs(urlsplit(r.headers["location"]).query).items()}
        claims.update(iss="https://accounts.google.com", aud="cid", nonce=q["nonce"], exp=time.time() + 60,
                      sub="1", email="a@example.com", email_verified=True, name="가나다")
        return q

    def back(state):
        return client.get(f"/api/auth/google/callback?code=x&state={state}", follow_redirects=False).headers["location"]
    return start, back, claims, sent


def test_google_login_and_logout(client, google):
    start, back, _, sent = google
    q = start()
    assert q["redirect_uri"] == "http://testserver/api/auth/google/callback" and q["code_challenge_method"] == "S256"
    assert back(q["state"]) == "/#/today" and sent["code_verifier"]
    me = client.get("/api/auth/me").json()
    assert me == {"user": {"email": "a@example.com", "name": "가나다", "test": False}, "mode": "google"}
    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").json()["user"] is None


@pytest.mark.parametrize("bad", [{"aud": "other"}, {"nonce": "x"}, {"exp": 1}, {"iss": "https://evil.example"}, {"email_verified": False}])
def test_bad_claims_are_refused(client, google, bad):
    start, back, claims, _ = google
    q = start()
    claims.update(bad)
    assert "login=failed" in back(q["state"])
    assert client.get("/api/auth/me").json()["user"] is None


def test_wrong_state_and_email(client, google, monkeypatch):
    start, back, _, _ = google
    start()
    assert "login=expired" in back("wrong")
    monkeypatch.setattr(config, "LOGIN_EMAILS", {"b@example.com"})
    assert "login=denied" in back(start()["state"])
    assert client.get("/api/auth/me").json()["user"] is None
    assert client.post("/api/auth/test").status_code == 404   # 키가 있으면 테스트 계정은 꺼진다


def test_test_login_without_keys(client):
    assert client.get("/api/auth/me").json() == {"user": None, "mode": "test"}
    assert client.get("/api/auth/google").status_code == 503
    client.post("/api/auth/test")
    assert client.get("/api/auth/me").json()["user"]["test"] is True
