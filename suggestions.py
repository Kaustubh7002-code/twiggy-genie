from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Header

from db import get_conn

router = APIRouter()
IST = timezone(timedelta(hours=5, minutes=30))

# (start hour, end hour, label, dish-name keywords)
SLOTS = [
    (6, 11, "breakfast", ["Idli", "Dosa", "Upma", "Vada", "Poha"]),
    (11, 16, "lunch", ["Biryani", "Thali", "Rice", "Paneer", "Dal"]),
    (16, 19, "evening snack", ["Chaat", "Pani Puri", "Vada Pav", "Bhel", "Samosa"]),
    (19, 23, "dinner", ["Paneer", "Noodles", "Curry", "Roti", "Fried Rice"]),
]
LATE_NIGHT = ("late night", ["Roll", "Fries", "Sandwich", "Biryani"])


@router.get("/api/suggestions")
def suggestions(city: str | None = None, authorization: str | None = Header(default=None)):
    hour = datetime.now(IST).hour
    label, keywords = next(
        ((lbl, kw) for lo, hi, lbl, kw in SLOTS if lo <= hour < hi), LATE_NIGHT
    )

    # Defaults for anonymous visitors: vegetarian, no allergies
    diet, user_city, allergens = "veg", None, set()
    if authorization and authorization.startswith("Bearer "):
        conn = get_conn()
        user = conn.execute(
            "SELECT diet, city, allergens FROM users WHERE token = ?", (authorization[7:],)
        ).fetchone()
        conn.close()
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
        f"WHERE r.city = ? AND r.is_open = 1 {veg_clause} {jain_clause} AND ({name_clause}) "
        "ORDER BY r.rating DESC, d.price LIMIT 20"
    )
    conn = get_conn()
    rows = conn.execute(sql, [city, *[f"%{k}%" for k in keywords]]).fetchall()
    conn.close()

    # Never suggest a dish that contains one of the user's allergens
    picks = []
    for r in rows:
        dish_allergens = set((r["allergens"] or "").split(";")) - {""}
        if dish_allergens & allergens:
            continue
        picks.append({k: r[k] for k in ("id", "name", "price", "restaurant_id", "restaurant")})
        if len(picks) == 5:
            break

    return {"time_slot": label, "city": city, "suggestions": picks}