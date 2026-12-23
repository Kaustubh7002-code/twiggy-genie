import sqlite3
from pathlib import Path
import pandas as pd

data_dir = Path("data")
restaurants = pd.read_csv(next(data_dir.rglob("restaurants.csv")))
dishes = pd.read_csv(next(data_dir.rglob("dishes.csv")))

conn = sqlite3.connect("twiggy.db")
restaurants.to_sql("restaurants", conn, if_exists="replace", index=False)
dishes.to_sql("dishes", conn, if_exists="replace", index=False)
conn.close()

print("Database created: twiggy.db")
conn = sqlite3.connect("twiggy.db")
conn.executescript("""
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token TEXT UNIQUE NOT NULL,
    diet TEXT NOT NULL,
    allergens TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL,
    budget INTEGER NOT NULL DEFAULT 500
);
CREATE TABLE IF NOT EXISTS cart_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    dish_id TEXT NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 1,
    FOREIGN KEY (user_id) REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    restaurant_id TEXT NOT NULL,
    total INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'PLACED',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id)
);
""")
conn.commit()
conn.close()
print("Tables ready")