"""설정: 환경 변수로 바꿀 수 있는 값."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
SEEDS_DIR = ROOT / "seeds"
DB_PATH = Path(os.environ.get("QEP_DB", str(ROOT / "data" / "qep.db")))
API_BASE = "http://openapi.q-net.or.kr/api/service/rest/"   # 한국산업인력공단 공식 API (https 미지원, 키 없이 응답)
CACHE_HOURS = 24
CALENDAR_DAYS = 7      # 전체 일정은 종목마다 한 번씩 물어야 해서 일주일에 한 번만 새로 받는다

# 구글 로그인 (테스트). 값은 .env 에 둔다
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
LOGIN_EMAILS = {e.strip().lower() for e in os.environ.get("QEP_LOGIN_EMAILS", "").split(",") if e.strip()}
BASE_URL = os.environ.get("QEP_BASE_URL", "http://localhost:8200").rstrip("/")
LOGIN_DAYS = 30
