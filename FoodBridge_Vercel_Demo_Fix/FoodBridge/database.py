import os
import psycopg2
from psycopg2.extras import RealDictCursor
from flask import g

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    phone TEXT,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('donor','ngo','admin')),
    account_status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS donor_profiles (
    donor_id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL UNIQUE REFERENCES users(user_id) ON DELETE CASCADE,
    address TEXT,
    area TEXT,
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION
);

CREATE TABLE IF NOT EXISTS ngo_profiles (
    ngo_id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL UNIQUE REFERENCES users(user_id) ON DELETE CASCADE,
    ngo_name TEXT NOT NULL,
    description TEXT DEFAULT '',
    address TEXT,
    area TEXT,
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION,
    beneficiary_count INTEGER DEFAULT 0,
    accepted_food_types TEXT DEFAULT 'Vegetarian',
    food_preferences TEXT DEFAULT '',
    receiving_days TEXT DEFAULT 'Monday to Saturday',
    receiving_start_time TEXT DEFAULT '09:00',
    receiving_end_time TEXT DEFAULT '19:00',
    availability_status TEXT DEFAULT 'available',
    verification_status TEXT DEFAULT 'pending'
);

CREATE TABLE IF NOT EXISTS donations (
    donation_id SERIAL PRIMARY KEY,
    donor_id INTEGER NOT NULL REFERENCES users(user_id),
    food_name TEXT NOT NULL,
    food_category TEXT NOT NULL,
    food_type TEXT NOT NULL,
    description TEXT,
    available_quantity INTEGER NOT NULL CHECK(available_quantity > 0),
    quantity_unit TEXT NOT NULL,
    donation_date TEXT,
    preparation_datetime TEXT,
    preferred_collection_time TEXT,
    collection_deadline TEXT,
    address TEXT,
    area TEXT,
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION,
    storage_information TEXT,
    additional_instructions TEXT,
    donor_declaration INTEGER NOT NULL DEFAULT 0,
    donor_declaration_accepted_at TEXT,
    donation_status TEXT NOT NULL DEFAULT 'Available',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS food_requests (
    request_id SERIAL PRIMARY KEY,
    donation_id INTEGER NOT NULL REFERENCES donations(donation_id),
    ngo_id INTEGER NOT NULL REFERENCES ngo_profiles(ngo_id),
    requested_quantity INTEGER NOT NULL CHECK(requested_quantity > 0),
    approved_quantity INTEGER NOT NULL DEFAULT 0,
    request_message TEXT,
    request_status TEXT NOT NULL DEFAULT 'Pending',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(donation_id, ngo_id)
);

CREATE TABLE IF NOT EXISTS notifications (
    notification_id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(user_id),
    notification_message TEXT NOT NULL,
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS donation_status_history (
    history_id SERIAL PRIMARY KEY,
    donation_id INTEGER NOT NULL REFERENCES donations(donation_id),
    request_id INTEGER REFERENCES food_requests(request_id),
    previous_status TEXT,
    new_status TEXT NOT NULL,
    updated_by INTEGER REFERENCES users(user_id),
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS password_reset_tokens (
    token_id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


class PostgresDB:
    """Thin wrapper around psycopg2 so existing SQLite-style db.execute() calls keep working."""
    def __init__(self, conn):
        self.conn = conn

    def execute(self, query, params=None):
        # Convert SQLite '?' placeholders to Postgres '%s'
        pg_query = query.replace("?", "%s")
        cur = self.conn.cursor(cursor_factory=RealDictCursor)
        cur.execute(pg_query, params or ())
        return cur

    def executescript(self, script):
        cur = self.conn.cursor()
        cur.execute(script)
        cur.close()

    def commit(self):
        self.conn.commit()

    def rollback(self):
        self.conn.rollback()

    def close(self):
        self.conn.close()


def get_db():
    if "db" not in g:
        database_url = os.environ.get("DATABASE_URL")
        if not database_url:
            raise RuntimeError("DATABASE_URL environment variable is not set.")
        conn = psycopg2.connect(database_url)
        g.db = PostgresDB(conn)
    return g.db


def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _ensure_column(db, table_name, column_name, definition):
    row = db.execute(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_name = %s AND column_name = %s
        """,
        (table_name, column_name),
    ).fetchone()
    if not row:
        db.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}")


def init_db(app):
    with app.app_context():
        db = get_db()
        db.executescript(SCHEMA)
        _ensure_column(db, "donations", "donor_declaration", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(db, "donations", "donor_declaration_accepted_at", "TEXT")
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_password_reset_tokens_user_id ON password_reset_tokens(user_id)"
        )
        db.commit()
    app.teardown_appcontext(close_db)
