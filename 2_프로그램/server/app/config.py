"""설정: 환경 변수로 바꿀 수 있는 값."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEEDS_DIR = ROOT / "seeds"
DB_PATH = Path(os.environ.get("QEP_DB", str(ROOT / "data" / "qep.db")))
API_BASE = "http://openapi.q-net.or.kr/api/service/rest/"   # 한국산업인력공단 공식 API (https 미지원, 키 없이 응답)
CACHE_HOURS = 24
