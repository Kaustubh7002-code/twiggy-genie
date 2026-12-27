import random
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Header, HTTPException

from db import get_conn

router = APIRouter()
IST = timezone(timedelta(hours=5, minutes=30))

SLOTS = [
    (6, 11, "breakfast", ["Idli", "Dosa", "Upma", "Vada", "Poha"]),
    (11, 16, "lunch", ["Biryani", "Thali", "Rice", "Paneer", "Dal"]),
    (16, 19, "evening snack", ["Chaat", "Pani Puri", "Vada Pav", "Bhel", "Samosa"]),
    (19, 23, "dinner", ["Paneer", "Noodles", "Curry", "Roti", "Fried Rice"]),
]
LATE_NIGHT = ("late night", ["Roll", "Fries", "Sandwich", "Biryani"])


def _user_or_none(authorization):
    if not authorization or not authorization.startswith("Bearer "):
        return None
    conn = get_conn()
    user = conn.execute("SELECT * FROM users WHERE token = ?", (authorization[7:],)).fetchone()
    conn.close()
    return dict(user) if user else None


@router.get("/api/suggestions")
def suggestions(city: str | None = None, authorization: str | None = Header(default=None)):
    hour = datetime.now(IST).hour
    label, keywords = next(
        ((lbl, kw) for lo, hi, lbl, kw in SLOTS if lo <= hour < hi), LATE_NIGHT
    )

    # Defaults for anonymous visitors: vegetarian, no allergies
    diet, user_city, allergens = "veg", None, set()
    user = _user_or_none(authorization)
    if user:
        diet, user_city = user["diet"], user["city"]
        allergens = set(user["allergens"].split(";")) - {""}
    city = city or user_city or "Bengaluru"

    veg_clause = "AND d.veg_type = 'veg'" if diet in ("veg", "jain") else ""
    jain_clause = "AND d.jain_friendly = 1" if diet == "jain" else ""
    name_clause = " OR ".join(["d.name LIKE ?"] * len(keywords))
    sql = (
        "SELECT d.id, d.name, d.price, d.veg_type, d.allergens, "
        "r.id AS restaurant_id, r.name AS restaurant "
        "FROM dishes d JOIN restaurants r ON d.restaurant_id = r.id "
        f"WHERE r.city = ? AND r.is_open = 1 {veg_clause} {jain_clause} AND ({name_clause})"
    )
    conn = get_conn()
    rows = conn.execute(sql, [city, *[f"%{k}%" for k in keywords]]).fetchall()
    conn.close()

    # Shuffle so each click shows a different mix
    candidates = list(rows)
    random.shuffle(candidates)
    picks, seen_restaurants, seen_names = [], set(), set()
    for r in candidates:
        dish_allergens = set((r["allergens"] or "").split(";")) - {""}
        if dish_allergens & allergens:
            continue
        if r["restaurant_id"] in seen_restaurants or r["name"] in seen_names:
            continue
        seen_restaurants.add(r["restaurant_id"])
        seen_names.add(r["name"])
        picks.append({k: r[k] for k in ("id", "name", "price", "restaurant_id", "restaurant")})
        if len(picks) == 5:
            break

    return {"time_slot": label, "city": city, "suggestions": picks}


# ----- G2: your usual restaurant (most-ordered) -----

@router.get("/api/usual")
def usual_restaurant(authorization: str | None = Header(default=None)):
    user = _user_or_none(authorization)
    if user is None:
        raise HTTPException(status_code=401, detail="missing or invalid token")
    conn = get_conn()
    row = conn.execute(
        "SELECT r.name AS restaurant, COUNT(*) AS n FROM orders o "
        "JOIN restaurants r ON o.restaurant_id = r.id "
        "WHERE o.user_id = ? GROUP BY r.name ORDER BY n DESC LIMIT 1",
        (user["id"],),
    ).fetchone()
    conn.close()
    if row is None:
        return {"restaurant": None, "orders": 0}
    return {"restaurant": row["restaurant"], "orders": int(row["n"])}


# ----- Orders -----

def order_status(status: str, minutes: float) -> str:
    """Same timeline as the order simulator in main.py."""
    if status == "CANCELLED":
        return "CANCELLED"
    if minutes < 1:
        return "PLACED"
    if minutes < 2:
        return "ACCEPTED"
    if minutes < 5:
        return "PREPARING"
    if minutes < 8:
        return "OUT_FOR_DELIVERY"
    return "DELIVERED"


@router.get("/api/orders")
def my_orders(authorization: str | None = Header(default=None)):
    user = _user_or_none(authorization)
    if user is None:
        raise HTTPException(status_code=401, detail="missing or invalid token")
    conn = get_conn()
    rows = conn.execute(
        "SELECT o.id, o.total, o.status, "
        "EXTRACT(EPOCH FROM (now() - o.created_at)) / 60.0 AS minutes_elapsed, "
        "r.name AS restaurant "
        "FROM orders o JOIN restaurants r ON o.restaurant_id = r.id "
        "WHERE o.user_id = ? ORDER BY o.id DESC LIMIT 10",
        (user["id"],),
    ).fetchall()
    conn.close()
    orders = []
    for r in rows:
        minutes = float(r["minutes_elapsed"] or 0)
        orders.append({
            "order_id": r["id"],
            "restaurant": r["restaurant"],
            "total": r["total"],
            "status": order_status(r["status"], minutes),
            "minutes_since_placed": round(minutes, 1),
        })
    return {"orders": orders}