# 합격노트 서버

```bash
cd "2_프로그램/server"
/opt/homebrew/bin/python3.12 -m venv .venv      # 처음 한 번 (폴더를 옮기면 다시 만든다)
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --port 8200      # http://localhost:8200
```

- 테스트: `.venv/bin/python -m pytest -q` (외부 API를 부르지 않음)
- 풀이 기록: `data/qep.db` (git 제외). 위치는 환경 변수 `QEP_DB` 로 바꾼다
- 자체 제작 문제: `seeds/종목코드_이름.csv` 를 넣고 다시 켜면 새 문제만 더해진다
- 무엇을 하는지: [`03_기능명세`](../../1_기획문서/03_기능명세.md)
