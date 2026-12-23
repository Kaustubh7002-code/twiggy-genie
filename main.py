import sqlite3
import secrets
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI()
DB = "twiggy.db"


def get_conn():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn


class EvalProfile(BaseModel):
    diet: str
    allergens: list[str] = []
    city: str
    budget: int = 500


@app.post("/api/eval/token")
def create_eval_token(profile: EvalProfile):
    if profile.diet not in ("veg", "jain", "eggetarian", "nonveg"):
        raise HTTPException(status_code=400, detail="invalid diet")
    token = secrets.token_urlsafe(24)
    conn = get_conn()
    conn.execute(
        "INSERT INTO users (token, diet, allergens, city, budget) VALUES (?, ?, ?, ?, ?)",
        (token, profile.diet, ";".join(profile.allergens), profile.city, profile.budget),
    )
    conn.commit()
    conn.close()
    return {"token": token}


@app.get("/api/restaurants")
def list_restaurants(city: str | None = None):
    conn = get_conn()
    if city:
        rows = conn.execute("SELECT * FROM restaurants WHERE city = ?", (city,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM restaurants").fetchall()
    conn.close()
    return [dict(r) for r in rows]