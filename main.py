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

from fastapi import Header


def get_user(authorization: str | None):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing token")
    conn = get_conn()
    user = conn.execute("SELECT * FROM users WHERE token = ?", (authorization[7:],)).fetchone()
    conn.close()
    if user is None:
        raise HTTPException(status_code=401, detail="invalid token")
    return dict(user)


def dish_problem(dish, user):
    """Returns a reason if the dish breaks the user's rules, otherwise None."""
    diet = user["diet"]
    veg_type = dish["veg_type"]
    if diet == "veg" and veg_type != "veg":
        return "not vegetarian"
    if diet == "eggetarian" and veg_type == "nonveg":
        return "not eggetarian"
    if diet == "jain" and (veg_type != "veg" or not dish["jain_friendly"]):
        return "not jain-friendly"
    dish_allergens = set((dish["allergens"] or "").split(";")) - {""}
    user_allergens = set(user["allergens"].split(";")) - {""}
    if dish_allergens & user_allergens:
        return "contains an allergen: " + ", ".join(sorted(dish_allergens & user_allergens))
    return None


class CartAdd(BaseModel):
    dish_id: str
    quantity: int = 1


@app.post("/api/cart/items")
def add_to_cart(item: CartAdd, authorization: str | None = Header(default=None)):
    user = get_user(authorization)
    if item.quantity < 1:
        raise HTTPException(status_code=400, detail="quantity must be at least 1")
    conn = get_conn()
    dish = conn.execute(
        "SELECT d.*, r.is_open FROM dishes d JOIN restaurants r ON d.restaurant_id = r.id WHERE d.id = ?",
        (item.dish_id,),
    ).fetchone()
    if dish is None:
        conn.close()
        raise HTTPException(status_code=404, detail="dish not found")
    if not dish["is_open"]:
        conn.close()
        raise HTTPException(status_code=400, detail="restaurant is closed")
    problem = dish_problem(dish, user)
    if problem:
        conn.close()
        raise HTTPException(status_code=400, detail=problem)
    # A cart holds items from one restaurant only
    other = conn.execute(
        "SELECT 1 FROM cart_items c JOIN dishes d ON c.dish_id = d.id "
        "WHERE c.user_id = ? AND d.restaurant_id != ?",
        (user["id"], dish["restaurant_id"]),
    ).fetchone()
    if other:
        conn.close()
        raise HTTPException(status_code=400, detail="cart already has items from another restaurant")
    conn.execute(
        "INSERT INTO cart_items (user_id, dish_id, quantity) VALUES (?, ?, ?)",
        (user["id"], item.dish_id, item.quantity),
    )
    conn.commit()
    conn.close()
    return {"added": item.dish_id, "quantity": item.quantity}


@app.get("/api/cart")
def view_cart(authorization: str | None = Header(default=None)):
    user = get_user(authorization)
    conn = get_conn()
    rows = conn.execute(
        "SELECT c.id, d.id AS dish_id, d.name, d.price, c.quantity, d.restaurant_id "
        "FROM cart_items c JOIN dishes d ON c.dish_id = d.id WHERE c.user_id = ?",
        (user["id"],),
    ).fetchall()
    conn.close()
    items = [dict(r) for r in rows]
    total = sum(i["price"] * i["quantity"] for i in items)
    return {"items": items, "total": total}

@app.get("/api/restaurants/{restaurant_id}/menu")
def get_menu(restaurant_id: str):
    conn = get_conn()
    restaurant = conn.execute("SELECT * FROM restaurants WHERE id = ?", (restaurant_id,)).fetchone()
    if restaurant is None:
        conn.close()
        raise HTTPException(status_code=404, detail="restaurant not found")
    rows = conn.execute(
        "SELECT id, name, veg_type, jain_friendly, spice_level, allergens, price, prep_minutes "
        "FROM dishes WHERE restaurant_id = ?",
        (restaurant_id,),
    ).fetchall()
    conn.close()
    return {"restaurant": dict(restaurant), "dishes": [dict(r) for r in rows]}