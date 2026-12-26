import math
import os
from pathlib import Path

import pandas as pd
import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

load_dotenv()
DATABASE_URL = os.environ.get("DATABASE_URL", "")
DATA_DIR = Path(__file__).with_name("data")

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS restaurants (
        id TEXT PRIMARY KEY, name TEXT, city TEXT, cuisine TEXT, description TEXT,
        lat DOUBLE PRECISION, lng DOUBLE PRECISION, rating DOUBLE PRECISION,
        open_hours TEXT, is_open INTEGER, price_band INTEGER)""",
    """CREATE TABLE IF NOT EXISTS dishes (
        id TEXT PRIMARY KEY, restaurant_id TEXT, name TEXT, veg_type TEXT,
        jain_friendly INTEGER, spice_level INTEGER, allergens TEXT, price INTEGER,
        prep_minutes INTEGER, rating DOUBLE PRECISION)""",
    """CREATE TABLE IF NOT EXISTS users (
        id SERIAL PRIMARY KEY, token TEXT UNIQUE NOT NULL, diet TEXT NOT NULL,
        allergens TEXT NOT NULL DEFAULT '', city TEXT NOT NULL,
        budget INTEGER NOT NULL DEFAULT 500, address TEXT NOT NULL DEFAULT '',
        email TEXT UNIQUE, password_hash TEXT)""",
    """CREATE TABLE IF NOT EXISTS cart_items (
        id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
        dish_id TEXT NOT NULL, quantity INTEGER NOT NULL DEFAULT 1)""",
    """CREATE TABLE IF NOT EXISTS orders (
        id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
        restaurant_id TEXT NOT NULL, total INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'PLACED',
        created_at TIMESTAMPTZ NOT NULL DEFAULT now())""",
    """CREATE TABLE IF NOT EXISTS confirmations (
        id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, restaurant_id TEXT NOT NULL,
        total INTEGER NOT NULL, expires_at DOUBLE PRECISION NOT NULL,
        used INTEGER NOT NULL DEFAULT 0)""",
]


class Conn:
    """Thin wrapper so the SQL can keep using ? placeholders."""

    def __init__(self, raw):
        self.raw = raw

    def execute(self, sql, params=()):
        return self.raw.execute(sql.replace("?", "%s"), params)

    def commit(self):
        self.raw.commit()

    def close(self):
        self.raw.close()


def get_conn():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not set")
    return Conn(psycopg.connect(DATABASE_URL, row_factory=dict_row))


def _clean(value):
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    if hasattr(value, "item"):
        return value.item()
    return value


def _flag(value):
    return 1 if str(value).strip().lower() in ("true", "1", "1.0") else 0


def _seed(conn):
    restaurants = pd.read_csv(next(DATA_DIR.rglob("restaurants.csv"))).to_dict("records")
    dishes = pd.read_csv(next(DATA_DIR.rglob("dishes.csv"))).to_dict("records")
    rest_rows = [
        (r["id"], r["name"], r["city"], r["cuisine"], _clean(r["description"]),
         float(r["lat"]), float(r["lng"]), float(r["rating"]), r["open_hours"],
         _flag(r["is_open"]), int(r["price_band"]))
        for r in restaurants
    ]
    dish_rows = [
        (d["id"], d["restaurant_id"], d["name"], d["veg_type"], _flag(d["jain_friendly"]),
         int(d["spice_level"]), _clean(d["allergens"]), int(d["price"]),
         int(d["prep_minutes"]), float(d["rating"]))
        for d in dishes
    ]
    with conn.raw.cursor() as cur:
        cur.executemany(
            "INSERT INTO restaurants VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", rest_rows)
        cur.executemany(
            "INSERT INTO dishes VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", dish_rows)


def init_db():
    """Creates the tables if missing and loads the dataset once. Safe to run on every start."""
    conn = get_conn()
    for statement in SCHEMA:
        conn.execute(statement)
    conn.commit()
    count = conn.execute("SELECT COUNT(*) AS n FROM restaurants").fetchone()["n"]
    if count == 0:
        _seed(conn)
        conn.commit()
    conn.close()