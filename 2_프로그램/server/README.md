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
- 구글 로그인(테스트): 키가 없으면 왼쪽 아래에 **테스트 로그인**(가짜 계정, 이 컴퓨터에서만)이 나온다. 실제 구글 계정을 쓰려면
  1. [Google Cloud 콘솔](https://console.cloud.google.com/auth/overview)에서 프로젝트를 만들고 대상을 **외부**, 게시 상태를 **테스트**로 둔 뒤 테스트 사용자에 내 이메일을 넣는다
  2. 클라이언트 만들기 → **웹 애플리케이션** → 승인된 리디렉션 URI에 `http://localhost:8200/api/auth/google/callback`
  3. `.env.example` 을 `.env` 로 복사해 클라이언트 ID와 비밀번호를 넣고 서버를 다시 켠다
- 무엇을 하는지: [`03_기능명세`](../../1_기획문서/03_기능명세.md)
