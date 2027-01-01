"""구글 로그인 (테스트). 이름과 이메일만 받고, 학습 기록은 아직 계정별로 나누지 않는다.

구글 클라이언트 키가 .env 에 있으면 실제 구글 로그인을, 없으면 이 컴퓨터에서만 되는 테스트 계정 로그인을 쓴다.
"""
import base64
import hashlib
import json
import secrets
from datetime import datetime, timedelta
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse

from . import config, db

router = APIRouter(prefix="/api/auth")
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SESSION, FLOW = "qep_session", "qep_login"
CALLBACK = "/api/auth/google/callback"


def enabled() -> bool:
    return bool(config.GOOGLE_CLIENT_ID and config.GOOGLE_CLIENT_SECRET)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _secure() -> bool:
    return config.BASE_URL.startswith("https://")


def _home(error: str = "") -> RedirectResponse:
    r = RedirectResponse(f"/?login={error}#/today" if error else "/#/today", 303)
    r.delete_cookie(FLOW, path="/api/auth")
    return r


def _sign_in(response, sub: str, email: str, name: str):
    token, now = secrets.token_urlsafe(32), datetime.now()
    with db.connect() as con:
        con.execute("DELETE FROM logins WHERE expires_at<?", (now.isoformat(timespec="seconds"),))
        con.execute("INSERT INTO users VALUES (?,?,?,?) ON CONFLICT(sub) DO UPDATE SET email=excluded.email, name=excluded.name",
                    (sub, email, name, now.isoformat(timespec="seconds")))
        con.execute("INSERT INTO logins VALUES (?,?,?)",   # 쿠키 값은 그대로 두지 않고 해시만 저장한다
                    (_hash(token), sub, (now + timedelta(days=config.LOGIN_DAYS)).isoformat(timespec="seconds")))
    response.set_cookie(SESSION, token, max_age=config.LOGIN_DAYS * 86400, httponly=True, samesite="lax", secure=_secure())
    return response


def current_user(request: Request) -> dict | None:
    token = request.cookies.get(SESSION)
    if not token:
        return None
    with db.connect() as con:
        row = con.execute("SELECT u.sub, u.email, u.name FROM logins l JOIN users u ON u.sub=l.sub WHERE l.token=? AND l.expires_at>=?",
                          (_hash(token), datetime.now().isoformat(timespec="seconds"))).fetchone()
    return {"email": row["email"], "name": row["name"], "test": row["sub"] == "test"} if row else None


@router.get("/me")
def me(request: Request):
    return {"user": current_user(request), "mode": "google" if enabled() else "test"}


@router.post("/logout")
def logout(request: Request):
    with db.connect() as con:
        con.execute("DELETE FROM logins WHERE token=?", (_hash(request.cookies.get(SESSION, "")),))
    r = JSONResponse({"ok": True})
    r.delete_cookie(SESSION)
    return r


@router.post("/test")
def test_login(request: Request):
    """구글 키를 넣기 전에 로그인 흐름을 보는 가짜 계정. 이 컴퓨터에서 연 화면에서만 되고, 키를 넣으면 꺼진다."""
    if enabled() or not request.client or request.client.host not in ("127.0.0.1", "::1", "testclient"):
        raise HTTPException(404, "테스트 로그인을 쓸 수 없습니다")
    return _sign_in(JSONResponse({"ok": True}), "test", "test@example.com", "테스트 계정")


@router.get("/google")
def google(request: Request):
    if not enabled():
        raise HTTPException(503, "구글 로그인 키가 아직 없습니다")
    if request.url.netloc != urlsplit(config.BASE_URL).netloc:   # 돌아올 주소와 쿠키의 주소를 맞춘다
        return RedirectResponse(config.BASE_URL + "/api/auth/google", 303)
    flow = {k: secrets.token_urlsafe(32) for k in ("state", "nonce", "verifier")}
    challenge = base64.urlsafe_b64encode(hashlib.sha256(flow["verifier"].encode()).digest()).rstrip(b"=").decode()
    r = RedirectResponse(AUTH_URL + "?" + urlencode({
        "client_id": config.GOOGLE_CLIENT_ID, "redirect_uri": config.BASE_URL + CALLBACK, "response_type": "code",
        "scope": "openid email profile", "state": flow["state"], "nonce": flow["nonce"],
        "code_challenge": challenge, "code_challenge_method": "S256", "prompt": "select_account"}), 303)
    r.set_cookie(FLOW, base64.urlsafe_b64encode(json.dumps(flow).encode()).decode(), max_age=600, path="/api/auth",
                 httponly=True, samesite="lax", secure=_secure())
    return r


def _claims(id_token: str) -> dict:
    body = id_token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))


@router.get("/google/callback")
def callback(request: Request, code: str = "", state: str = "", error: str = ""):
    try:
        flow = json.loads(base64.urlsafe_b64decode(request.cookies.get(FLOW, "")))
        known = secrets.compare_digest(flow["state"].encode(), state.encode())
    except (ValueError, KeyError, TypeError):
        known = False
    if not known or not enabled():
        return _home("expired")
    if error or not code:
        return _home("cancelled")
    try:
        r = httpx.post(TOKEN_URL, timeout=15, data={
            "code": code, "client_id": config.GOOGLE_CLIENT_ID, "client_secret": config.GOOGLE_CLIENT_SECRET,
            "redirect_uri": config.BASE_URL + CALLBACK, "grant_type": "authorization_code", "code_verifier": flow["verifier"]})
        r.raise_for_status()
        c = _claims(r.json()["id_token"])   # 구글 서버에서 https로 바로 받은 값이라 서명 대신 내용만 확인한다
        good = (c["iss"] in ("https://accounts.google.com", "accounts.google.com") and c["aud"] == config.GOOGLE_CLIENT_ID
                and c["nonce"] == flow["nonce"] and c["exp"] > datetime.now().timestamp() and c.get("email_verified") is True)
        sub, email = "google:" + c["sub"], c["email"]
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        return _home("failed")
    if not good:
        return _home("failed")
    if config.LOGIN_EMAILS and email.lower() not in config.LOGIN_EMAILS:
        return _home("denied")
    return _sign_in(_home(), sub, email, c.get("name") or email)
