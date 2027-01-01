"""SQLite 저장소. 요청마다 연결을 열고 닫는다."""
import sqlite3
from contextlib import contextmanager

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS quals (          -- 종목 목록 (공식 API)
    jm_cd TEXT PRIMARY KEY, name TEXT NOT NULL, grade TEXT NOT NULL, kind TEXT NOT NULL,
    series_cd TEXT NOT NULL, field TEXT NOT NULL, subfield TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS qual_cache (     -- 종목별 일정·안내 (24시간 보관)
    jm_cd TEXT NOT NULL, part TEXT NOT NULL, data TEXT NOT NULL, fetched_at TEXT NOT NULL,
    PRIMARY KEY (jm_cd, part)
);
CREATE TABLE IF NOT EXISTS my_exams (
    jm_cd TEXT PRIMARY KEY,                 -- 종목코드. 실기는 뒤에 P를 붙여 필기와 따로 둔다 (1370P). 아래 표도 같다
    stage TEXT NOT NULL DEFAULT '필기', exam_date TEXT, daily INTEGER NOT NULL DEFAULT 20,
    subjects TEXT NOT NULL DEFAULT '[]',    -- 과목 이름 목록 (JSON, 사용자가 고칠 수 있음)
    plan_start TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS plan_done (jm_cd TEXT NOT NULL, day TEXT NOT NULL, PRIMARY KEY (jm_cd, day));
CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY, jm_cd TEXT NOT NULL, subject TEXT NOT NULL, stem TEXT NOT NULL,
    choices TEXT NOT NULL, answer INTEGER NOT NULL, explanation TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '', hash TEXT NOT NULL, hidden INTEGER NOT NULL DEFAULT 0,
    model TEXT NOT NULL DEFAULT '',         -- 필답형 모범답안. 있으면 스스로 채점한다 (1 맞음, 2 틀림)
    UNIQUE (jm_cd, hash)
);
CREATE TABLE IF NOT EXISTS sessions (       -- 한 번의 풀이 (연습·복습·모의고사)
    id INTEGER PRIMARY KEY, jm_cd TEXT NOT NULL, mode TEXT NOT NULL, question_ids TEXT NOT NULL,
    minutes INTEGER, started_at TEXT NOT NULL, finished_at TEXT, result TEXT
);
CREATE TABLE IF NOT EXISTS answers (
    session_id INTEGER NOT NULL REFERENCES sessions(id), question_id INTEGER NOT NULL REFERENCES questions(id),
    chosen INTEGER NOT NULL, correct INTEGER, at TEXT NOT NULL,   -- correct NULL = 모의고사 채점 전
    PRIMARY KEY (session_id, question_id)
);
CREATE TABLE IF NOT EXISTS users (sub TEXT PRIMARY KEY, email TEXT NOT NULL, name TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS logins (token TEXT PRIMARY KEY, sub TEXT NOT NULL REFERENCES users(sub), expires_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_answers_q ON answers(question_id, at);
"""


@contextmanager
def connect():
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(config.DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        with con:
            yield con
    finally:
        con.close()


def init():
    with connect() as con:
        old = con.execute("SELECT sql FROM sqlite_master WHERE name='my_exams'").fetchone()
        if old and "REFERENCES quals" in old["sql"]:   # 실기를 따로 담기 전에 만든 표를 옮긴다
            con.execute("ALTER TABLE my_exams RENAME TO my_exams_old")
        con.executescript(SCHEMA)
        if old and "REFERENCES quals" in old["sql"]:
            con.execute("INSERT INTO my_exams SELECT * FROM my_exams_old")
            con.execute("DROP TABLE my_exams_old")
        if "model" not in {r["name"] for r in con.execute("PRAGMA table_info(questions)")}:
            con.execute("ALTER TABLE questions ADD COLUMN model TEXT NOT NULL DEFAULT ''")
