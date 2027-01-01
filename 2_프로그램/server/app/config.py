"""설정: 환경 변수로 바꿀 수 있는 값."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEEDS_DIR = ROOT / "seeds"
DB_PATH = Path(os.environ.get("QEP_DB", str(ROOT / "data" / "qep.db")))
API_BASE = "http://openapi.q-net.or.kr/api/service/rest/"   # 한국산업인력공단 공식 API (https 미지원, 키 없이 응답)
CACHE_HOURS = 24
CALENDAR_DAYS = 7      # 전체 일정은 종목마다 한 번씩 물어야 해서 일주일에 한 번만 새로 받는다
