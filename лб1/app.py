from contextlib import asynccontextmanager
import os
import time
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import psycopg2


class NoteCreate(BaseModel):
    text: str


def get_connection():
    """Создаёт подключение к PostgreSQL по переменным окружения."""
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "db"),
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME", "notes_db"),
        user=os.getenv("DB_USER", "notes_user"),
        password=os.getenv("DB_PASSWORD", "notes_password"),
    )


def run_query(sql, params=None, fetch=None):
    """Выполняет SQL-запрос, фиксирует транзакцию и закрывает соединение."""
    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(sql, params)
            if fetch == "one":
                return cur.fetchone()
            if fetch == "all":
                return cur.fetchall()
            return None
    finally:
        conn.close()


def init_db(retries=5, delay=2):
    """Создаёт таблицу заметок при старте (с повторами, если БД ещё запускается)."""
    for attempt in range(1, retries + 1):
        try:
            run_query(
                """
                CREATE TABLE IF NOT EXISTS notes (
                    id SERIAL PRIMARY KEY,
                    text TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                """
            )
            return
        except psycopg2.OperationalError:
            if attempt == retries:
                raise
            time.sleep(delay)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Notes API", lifespan=lifespan)


@app.get("/")
def index():
    row = run_query("SELECT COUNT(*) FROM notes;", fetch="one")
    return {"service": "notes-api", "notes_count": row[0]}


@app.get("/health")
def health():
    run_query("SELECT 1;", fetch="one")
    return {"status": "ok"}


@app.get("/notes")
def list_notes():
    rows = run_query(
        "SELECT id, text, created_at FROM notes ORDER BY id;",
        fetch="all",
    )
    return [
        {"id": row[0], "text": row[1], "created_at": row[2].isoformat()}
        for row in rows
    ]


@app.post("/notes", status_code=201)
def create_note(note: NoteCreate):
    text = note.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Поле 'text' обязательно")

    row = run_query(
        "INSERT INTO notes (text) VALUES (%s) RETURNING id, text, created_at;",
        (text,),
        fetch="one",
    )
    return {"id": row[0], "text": row[1], "created_at": row[2].isoformat()}
