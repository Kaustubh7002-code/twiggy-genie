import hashlib
import hmac
import secrets
import sqlite3
import time
from math import asin, cos, radians, sin, sqrt

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

app = FastAPI()
DB = "twiggy.db"


def get_conn():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn


# Setup: confirmations table and the extra user columns (safe to run on every start)
_setup = get_conn()
_setup.execute(
    "CREATE TABLE IF NOT EXISTS confirmations ("
    "id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, restaurant_id TEXT NOT NULL, "
    "total INTEGER NOT NULL, expires_at REAL NOT NULL, used INTEGER NOT NULL DEFAULT 0)"
)
for column_sql in (
    "ALTER TABLE users ADD COLUMN address TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE users ADD COLUMN email TEXT",
    "ALTER TABLE users ADD COLUMN password_hash TEXT",
):
    try:
        _setup.execute(column_sql)
    except sqlite3.OperationalError:
        pass  # column already exists
_setup.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email ON users(email)")
_setup.commit()
_setup.close()


# ---------- Passwords (standard library only) ----------

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)
    return salt.hex() + "$" + digest.hex()


def verify_password(password: str, stored: str) -> bool:
    salt_hex, digest_hex = stored.split("$")
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), 200_000)
    return hmac.compare_digest(digest.hex(), digest_hex)


# ---------- Sign-up, log-in and profile (M1) ----------

class EvalProfile(BaseModel):
    diet: str
    allergens: list[str] = []
    city: str
    budget: int = 500
    address: str = ""
    email: str | None = None
    password: str | None = None


@app.post("/api/signup")
@app.post("/api/eval/token")
def create_eval_token(profile: EvalProfile):
    if profile.diet not in ("veg", "jain", "eggetarian", "nonveg"):
        raise HTTPException(status_code=400, detail="invalid diet")
    if bool(profile.email) != bool(profile.password):
        raise HTTPException(status_code=400, detail="send both email and password, or neither")
    password_hash = hash_password(profile.password) if profile.password else None
    token = secrets.token_urlsafe(24)
    conn = get_conn()
    try:
        conn.execute(
            "INSERT INTO users (token, diet, allergens, city, budget, address, email, password_hash) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (token, profile.diet, ";".join(profile.allergens), profile.city, profile.budget,
             profile.address, profile.email, password_hash),
        )
        conn.commit()
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=400, detail="email already registered")
    finally:
        conn.close()
    return {"token": token}


class LoginBody(BaseModel):
    email: str
    password: str


@app.post("/api/login")
def login(body: LoginBody):
    conn = get_conn()
    user = conn.execute("SELECT * FROM users WHERE email = ?", (body.email,)).fetchone()
    conn.close()
    if user is None or not user["password_hash"] or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="invalid email or password")
    return {"token": user["token"]}


def get_user(authorization: str | None):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing token")
    conn = get_conn()
    user = conn.execute("SELECT * FROM users WHERE token = ?", (authorization[7:],)).fetchone()
    conn.close()
    if user is None:
        raise HTTPException(status_code=401, detail="invalid token")
    return dict(user)


@app.get("/api/me")
def me(authorization: str | None = Header(default=None)):
    user = get_user(authorization)
    return {
        "id": user["id"], "diet": user["diet"], "city": user["city"],
        "budget": user["budget"], "address": user["address"], "email": user["email"],
    }


class ProfileUpdate(BaseModel):
    address: str | None = None
    budget: int | None = None


@app.patch("/api/me")
def update_me(body: ProfileUpdate, authorization: str | None = Header(default=None)):
    user = get_user(authorization)
    conn = get_conn()
    if body.address is not None:
        conn.execute("UPDATE users SET address = ? WHERE id = ?", (body.address, user["id"]))
    if body.budget is not None:
        conn.execute("UPDATE users SET budget = ? WHERE id = ?", (body.budget, user["id"]))
    conn.commit()
    conn.close()
    return me(authorization)


# ---------- Restaurants, search and ETA (M2) ----------

# City centres stand in for the user's location, since the app has no GPS
CITY_CENTRES = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}
TRAVEL_KMH = 20


def haversine_km(lat1, lng1, lat2, lng2):
    dlat = radians(lat2 - lat1)
    dlng = radians(lng2 - lng1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlng / 2) ** 2
    return 2 * 6371 * asin(sqrt(a))


@app.get("/api/restaurants")
def list_restaurants(
    city: str | None = None,
    cuisine: str | None = None,
    min_rating: float | None = None,
    veg_only: bool = False,
    max_price: int | None = None,
    max_eta: int | None = None,
):
    sql = "SELECT r.* FROM restaurants r WHERE 1=1"
    params = []
    if city:
        sql += " AND r.city = ?"
        params.append(city)
    if cuisine:
        sql += " AND LOWER(r.cuisine) = LOWER(?)"
        params.append(cuisine)
    if min_rating is not None:
        sql += " AND r.rating >= ?"
        params.append(min_rating)

    # One dish must satisfy all dish filters together (veg AND under the price)
    dish_conditions, dish_params = [], []
    if veg_only:
        dish_conditions.append("d.veg_type = 'veg'")
    if max_price is not None:
        dish_conditions.append("d.price <= ?")
        dish_params.append(max_price)
    dish_where = " AND ".join(dish_conditions) if dish_conditions else "1=1"
    if dish_conditions:
        sql += f" AND EXISTS (SELECT 1 FROM dishes d WHERE d.restaurant_id = r.id AND {dish_where})"
        params.extend(dish_params)
    sql += " ORDER BY r.rating DESC"

    conn = get_conn()
    rows = conn.execute(sql, params).fetchall()
    results = []
    for row in rows:
        restaurant = dict(row)
        # Prep time comes from the matching dishes only
        prep = conn.execute(
            f"SELECT MIN(d.prep_minutes) AS p FROM dishes d WHERE d.restaurant_id = ? AND {dish_where}",
            [restaurant["id"], *dish_params],
        ).fetchone()["p"] or 0
        # Travel time from the city centre to the restaurant
        origin = CITY_CENTRES.get(city or restaurant["city"], CITY_CENTRES.get(restaurant["city"]))
        km = haversine_km(origin[0], origin[1], restaurant["lat"], restaurant["lng"])
        travel = round(km / TRAVEL_KMH * 60)
        eta = prep + travel
        if max_eta is not None and eta > max_eta:
            continue
        restaurant["distance_km"] = round(km, 1)
        restaurant["prep_minutes"] = prep
        restaurant["eta_minutes"] = eta
        results.append(restaurant)
    conn.close()
    return results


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


# ---------- Cart ----------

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

    existing = conn.execute(
        "SELECT id FROM cart_items WHERE user_id = ? AND dish_id = ?",
        (user["id"], item.dish_id),
    ).fetchone()
    if existing:
        conn.execute(
            "UPDATE cart_items SET quantity = quantity + ? WHERE id = ?",
            (item.quantity, existing["id"]),
        )
    else:
        conn.execute(
            "INSERT INTO cart_items (user_id, dish_id, quantity) VALUES (?, ?, ?)",
            (user["id"], item.dish_id, item.quantity),
        )
    conn.commit()
    conn.close()
    return {"added": item.dish_id, "quantity": item.quantity}


@app.delete("/api/cart/items/{dish_id}")
def remove_from_cart(dish_id: str, authorization: str | None = Header(default=None)):
    user = get_user(authorization)
    conn = get_conn()
    conn.execute("DELETE FROM cart_items WHERE user_id = ? AND dish_id = ?", (user["id"], dish_id))
    conn.commit()
    conn.close()
    return {"removed": dish_id}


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


# ---------- Orders and order lifecycle (M2) ----------

@app.post("/api/orders/preview")
def preview_order(authorization: str | None = Header(default=None)):
    user = get_user(authorization)
    conn = get_conn()
    rows = conn.execute(
        "SELECT d.id AS dish_id, d.name, d.price, d.restaurant_id, c.quantity, r.is_open "
        "FROM cart_items c JOIN dishes d ON c.dish_id = d.id "
        "JOIN restaurants r ON d.restaurant_id = r.id WHERE c.user_id = ?",
        (user["id"],),
    ).fetchall()
    if not rows:
        conn.close()
        raise HTTPException(status_code=400, detail="cart is empty")
    if not all(r["is_open"] for r in rows):
        conn.close()
        raise HTTPException(status_code=400, detail="restaurant is closed")

    items = [dict(r) for r in rows]
    total = sum(i["price"] * i["quantity"] for i in items)
    confirmation_id = secrets.token_urlsafe(16)
    conn.execute(
        "INSERT INTO confirmations (id, user_id, restaurant_id, total, expires_at) VALUES (?, ?, ?, ?, ?)",
        (confirmation_id, user["id"], rows[0]["restaurant_id"], total, time.time() + 300),
    )
    conn.commit()
    conn.close()
    return {
        "confirmation_id": confirmation_id,
        "items": items,
        "total": total,
        "needs_extra_confirmation": total > 2000,
        "over_budget": total > user["budget"],
        "expires_in_seconds": 300,
    }


class ConfirmBody(BaseModel):
    confirmation_id: str
    extra_confirmed: bool = False


@app.post("/api/orders/place")
def place_order(body: ConfirmBody, authorization: str | None = Header(default=None)):
    user = get_user(authorization)
    conn = get_conn()
    conf = conn.execute(
        "SELECT * FROM confirmations WHERE id = ? AND user_id = ?",
        (body.confirmation_id, user["id"]),
    ).fetchone()
    if conf is None:
        conn.close()
        raise HTTPException(status_code=400, detail="invalid confirmation id")
    if conf["used"]:
        conn.close()
        raise HTTPException(status_code=400, detail="confirmation already used")
    if time.time() > conf["expires_at"]:
        conn.close()
        raise HTTPException(status_code=400, detail="confirmation expired, preview again")
    if conf["total"] > 2000 and not body.extra_confirmed:
        conn.close()
        raise HTTPException(status_code=400, detail="order above 2000 needs extra_confirmed=true")

    cur = conn.execute(
        "INSERT INTO orders (user_id, restaurant_id, total, status) VALUES (?, ?, ?, 'PLACED')",
        (user["id"], conf["restaurant_id"], conf["total"]),
    )
    conn.execute("UPDATE confirmations SET used = 1 WHERE id = ?", (body.confirmation_id,))
    conn.execute("DELETE FROM cart_items WHERE user_id = ?", (user["id"],))
    conn.commit()
    order_id = cur.lastrowid
    conn.close()
    return {"order_id": order_id, "status": "PLACED", "total": conf["total"]}


def simulated_status(order):
    if order["status"] == "CANCELLED":
        return "CANCELLED"
    minutes = order["minutes_elapsed"]
    if minutes < 1:
        return "PLACED"
    if minutes < 2:
        return "ACCEPTED"
    if minutes < 5:
        return "PREPARING"
    if minutes < 8:
        return "OUT_FOR_DELIVERY"
    return "DELIVERED"


def load_order(order_id: int, user_id: int):
    conn = get_conn()
    order = conn.execute(
        "SELECT *, (julianday('now') - julianday(created_at)) * 1440 AS minutes_elapsed "
        "FROM orders WHERE id = ? AND user_id = ?",
        (order_id, user_id),
    ).fetchone()
    conn.close()
    if order is None:
        raise HTTPException(status_code=404, detail="order not found")
    return order


@app.get("/api/orders/{order_id}")
def track_order(order_id: int, authorization: str | None = Header(default=None)):
    user = get_user(authorization)
    order = load_order(order_id, user["id"])
    return {
        "order_id": order["id"],
        "status": simulated_status(order),
        "total": order["total"],
        "restaurant_id": order["restaurant_id"],
    }


@app.post("/api/orders/{order_id}/cancel")
def cancel_order(order_id: int, authorization: str | None = Header(default=None)):
    user = get_user(authorization)
    order = load_order(order_id, user["id"])
    if simulated_status(order) not in ("PLACED", "ACCEPTED"):
        raise HTTPException(status_code=400, detail="order can no longer be cancelled")
    conn = get_conn()
    conn.execute("UPDATE orders SET status = 'CANCELLED' WHERE id = ?", (order_id,))
    conn.commit()
    conn.close()
    return {"order_id": order_id, "status": "CANCELLED"}


# ---------- Genie (chat page, chat API, confirm API) ----------

from genie import router as genie_router  # noqa: E402

app.include_router(genie_router)