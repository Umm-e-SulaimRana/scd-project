"""Account, profile and idea-version persistence."""
import hashlib
import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path


class PostgresConnection:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, query, params=()):
        return self.connection.execute(query.replace("?", "%s"), params)

    def executemany(self, query, params):
        with self.connection.cursor() as cursor:
            cursor.executemany(query.replace("?", "%s"), params)


@contextmanager
def database():
    if url := os.getenv("DATABASE_URL"):
        import psycopg

        with psycopg.connect(url) as connection:
            yield PostgresConnection(connection)
        return
    db = Path(os.getenv("APP_DATABASE", "/tmp/idea-app.sqlite3"))
    db.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db, timeout=10)
    try:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS accounts (email TEXT PRIMARY KEY, salt BLOB, digest BLOB, profile TEXT);
            CREATE TABLE IF NOT EXISTS sessions (digest TEXT PRIMARY KEY, email TEXT, expires INTEGER);
            CREATE TABLE IF NOT EXISTS versions (email TEXT, id TEXT, version INTEGER, idea TEXT, created_at INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (email, id, version));
        """)
        columns = {row[1] for row in connection.execute("PRAGMA table_info(versions)")}
        if "created_at" not in columns:
            connection.execute("ALTER TABLE versions ADD COLUMN created_at INTEGER NOT NULL DEFAULT 0")
        with connection:
            yield connection
    finally:
        connection.close()


def digest_password(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def register(email, password, profile):
    salt = secrets.token_bytes(16)
    with database() as db:
        db.execute("INSERT INTO accounts VALUES (?, ?, ?, ?)",
                   (email, salt, digest_password(password, salt), json.dumps(profile)))


def login(email, password):
    with database() as db:
        row = db.execute("SELECT salt, digest FROM accounts WHERE email = ?", (email,)).fetchone()
        check_salt = row[0] if row else b"\x00" * 16
        computed = digest_password(password, check_salt)
        if not row or not secrets.compare_digest(computed, row[1]):
            return None
        token = secrets.token_urlsafe(32)
        db.execute("DELETE FROM sessions WHERE expires < ?", (int(time.time()),))
        db.execute("INSERT INTO sessions VALUES (?, ?, ?)",
                   (hashlib.sha256(token.encode()).hexdigest(), email, int(time.time()) + 86400))
        return token


def authenticate(token):
    with database() as db:
        row = db.execute("SELECT email FROM sessions WHERE digest = ? AND expires > ?",
                         (hashlib.sha256(token.encode()).hexdigest(), time.time())).fetchone()
    return row[0] if row else None


def profile(email, update=None):
    with database() as db:
        if update is not None:
            db.execute("UPDATE accounts SET profile = ? WHERE email = ?", (json.dumps(update), email))
        raw = db.execute("SELECT profile FROM accounts WHERE email = ?", (email,)).fetchone()
    return json.loads(raw[0])


def save_ideas(email, ideas):
    with database() as db:
        db.executemany("INSERT INTO versions (email, id, version, idea, created_at) VALUES (?, ?, ?, ?, ?)", [
            (email, idea["id"], idea["verdict"]["version"], json.dumps(idea), time.time_ns()) for idea in ideas
        ])


def ideas(email, idea_id=None):
    with database() as db:
        if idea_id:
            rows = db.execute("SELECT idea FROM versions WHERE email = ? AND id = ? ORDER BY version DESC",
                              (email, idea_id)).fetchall()
        else:
            rows = db.execute("SELECT idea FROM versions WHERE email = ? ORDER BY created_at DESC, version DESC, id", (email,)).fetchall()
    return [json.loads(row[0]) for row in rows]
