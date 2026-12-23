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