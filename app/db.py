"""Camada de acesso a dados (SQLite).

Todo o SQL usado no projeto é simples e portável, o que facilita uma futura
migração para PostgreSQL (trocar este módulo por SQLAlchemy/psycopg).
"""
import sqlite3
from flask import g, current_app

SCHEMA = """
CREATE TABLE IF NOT EXISTS establishments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    segment TEXT DEFAULT '',
    description TEXT DEFAULT '',
    address TEXT DEFAULT '',
    phone TEXT DEFAULT '',
    extra_info TEXT DEFAULT '',
    timezone TEXT NOT NULL DEFAULT 'America/Sao_Paulo',
    slot_minutes INTEGER NOT NULL DEFAULT 30,
    capacity INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS assistants (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    establishment_id INTEGER NOT NULL REFERENCES establishments(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    personality TEXT DEFAULT '',
    tone TEXT DEFAULT 'acolhedor',
    formality TEXT DEFAULT 'neutro',
    greeting TEXT DEFAULT '',
    instructions TEXT DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS services (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    establishment_id INTEGER NOT NULL REFERENCES establishments(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    price REAL,
    duration_minutes INTEGER NOT NULL DEFAULT 30,
    professional TEXT DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS business_hours (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    establishment_id INTEGER NOT NULL REFERENCES establishments(id) ON DELETE CASCADE,
    weekday INTEGER NOT NULL,            -- 0 = segunda ... 6 = domingo
    open_time TEXT,
    close_time TEXT,
    closed INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS faqs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    establishment_id INTEGER NOT NULL REFERENCES establishments(id) ON DELETE CASCADE,
    question TEXT NOT NULL,
    answer TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS appointments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    establishment_id INTEGER NOT NULL REFERENCES establishments(id) ON DELETE CASCADE,
    service_id INTEGER REFERENCES services(id) ON DELETE SET NULL,
    customer_name TEXT NOT NULL,
    customer_phone TEXT NOT NULL,
    start_at TEXT NOT NULL,              -- 'AAAA-MM-DD HH:MM' (horário local do estabelecimento)
    end_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'agendado',  -- agendado|confirmado|cancelado|concluido|faltou
    notes TEXT DEFAULT '',
    source TEXT NOT NULL DEFAULT 'ia',   -- ia|admin
    conversation_id INTEGER,
    google_event_id TEXT,                -- id do evento no Google Calendar (se a integração estiver ligada)
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE INDEX IF NOT EXISTS idx_appt_est_start ON appointments(establishment_id, start_at);

CREATE TABLE IF NOT EXISTS conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    establishment_id INTEGER NOT NULL REFERENCES establishments(id) ON DELETE CASCADE,
    assistant_id INTEGER REFERENCES assistants(id) ON DELETE SET NULL,
    session_token TEXT NOT NULL,
    channel TEXT NOT NULL DEFAULT 'web',
    customer_name TEXT DEFAULT '',
    customer_phone TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',    -- active|human_handoff|closed
    handoff_reason TEXT DEFAULT '',
    topic TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    UNIQUE (establishment_id, session_token)
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL,                  -- user|assistant|human
    content TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE INDEX IF NOT EXISTS idx_msg_conv ON messages(conversation_id, id);
"""


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db():
    conn = get_db()
    conn.executescript(SCHEMA)
    # CREATE TABLE IF NOT EXISTS não altera bancos antigos: colunas novas entram aqui
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(appointments)")}
    if "google_event_id" not in cols:
        conn.execute("ALTER TABLE appointments ADD COLUMN google_event_id TEXT")
    conn.commit()


def init_app(app):
    app.teardown_appcontext(close_db)
    with app.app_context():
        init_db()


def query(sql, args=(), one=False):
    cur = get_db().execute(sql, args)
    rows = cur.fetchall()
    cur.close()
    if one:
        return rows[0] if rows else None
    return rows


def execute(sql, args=()):
    conn = get_db()
    cur = conn.execute(sql, args)
    conn.commit()
    last = cur.lastrowid
    cur.close()
    return last
