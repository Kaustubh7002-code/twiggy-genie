import os

import httpx
from mcp.server.fastmcp import Context, FastMCP
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

API = os.environ.get("TWIGGY_API", "http://127.0.0.1:8000")
PORT = int(os.environ.get("PORT", 8001))
# Free Render services can take up to a minute to wake up, so allow a long timeout
TIMEOUT = 60

mcp = FastMCP("twiggy", host="0.0.0.0", port=PORT)


def require_token(ctx: Context) -> str:
    """Reads the bearer token from the current HTTP request. The middleware has already checked it."""
    request = ctx.request_context.request
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        raise RuntimeError("not authenticated")
    return auth[7:]


class BearerAuth(BaseHTTPMiddleware):
    """Rejects any /mcp request that doesn't carry a valid user token."""

    async def dispatch(self, request, call_next):
        if request.url.path.startswith("/mcp"):
            auth = request.headers.get("authorization", "")
            if not auth.startswith("Bearer "):
                return JSONResponse({"error": "missing bearer token"}, status_code=401)
            try:
                async with httpx.AsyncClient(timeout=TIMEOUT) as client:
                    check = await client.get(f"{API}/api/me", headers={"Authorization": auth})
            except httpx.HTTPError:
                return JSONResponse(
                    {"error": "Twiggy backend is waking up. Retry in a minute."}, status_code=503
                )
            if check.status_code != 200:
                return JSONResponse({"error": "invalid token"}, status_code=401)
        return await call_next(request)


def _error(response) -> dict:
    try:
        return {"error": response.json().get("detail", "failed")}
    except ValueError:
        return {"error": "failed"}


def _strip_untrusted(data):
    """Removes free-text restaurant descriptions, which can carry injected instructions."""
    if isinstance(data, list):
        return [_strip_untrusted(item) for item in data]
    if isinstance(data, dict):
        cleaned = {k: v for k, v in data.items() if k != "description"}
        if isinstance(cleaned.get("restaurant"), dict):
            cleaned["restaurant"] = {k: v for k, v in cleaned["restaurant"].items() if k != "description"}
        return cleaned
    return data


# ---------- Public tools (no login needed) ----------

@mcp.tool()
def search_restaurants(
    city: str | None = None,
    cuisine: str | None = None,
    min_rating: float | None = None,
    veg_only: bool = False,
    jain_only: bool = False,
    max_price: int | None = None,
    max_eta: int | None = None,
) -> list[dict]:
    """Search restaurants. Filters: city, cuisine, min_rating, veg_only, jain_only (Jain-friendly veg dishes),
    max_price (rupees, applies to dishes), max_eta (minutes, prep plus travel)."""
    params = {"veg_only": str(veg_only).lower(), "jain_only": str(jain_only).lower()}
    for key, value in {"city": city, "cuisine": cuisine, "min_rating": min_rating,
                       "max_price": max_price, "max_eta": max_eta}.items():
        if value is not None:
            params[key] = value
    response = httpx.get(f"{API}/api/restaurants", params=params, timeout=TIMEOUT)
    response.raise_for_status()
    return _strip_untrusted(response.json())


@mcp.tool()
def get_menu(restaurant_id: str) -> dict:
    """Get all dishes of one restaurant, with diet, allergen and price details."""
    response = httpx.get(f"{API}/api/restaurants/{restaurant_id}/menu", timeout=TIMEOUT)
    response.raise_for_status()
    return _strip_untrusted(response.json())


# ---------- Cart tools (login needed) ----------

@mcp.tool()
def add_to_cart(ctx: Context, dish_id: str, quantity: int = 1) -> dict:
    """Add a dish to the user's cart. Server checks diet, allergens and restaurant status."""
    token = require_token(ctx)
    response = httpx.post(
        f"{API}/api/cart/items",
        headers={"Authorization": f"Bearer {token}"},
        json={"dish_id": dish_id, "quantity": quantity},
        timeout=TIMEOUT,
    )
    return _error(response) if response.status_code >= 400 else response.json()


@mcp.tool()
def remove_from_cart(ctx: Context, dish_id: str) -> dict:
    """Remove a dish from the user's cart."""
    token = require_token(ctx)
    response = httpx.delete(
        f"{API}/api/cart/items/{dish_id}",
        headers={"Authorization": f"Bearer {token}"},
        timeout=TIMEOUT,
    )
    return _error(response) if response.status_code >= 400 else response.json()


@mcp.tool()
def view_cart(ctx: Context) -> dict:
    """Show the items and total in the user's cart."""
    token = require_token(ctx)
    response = httpx.get(f"{API}/api/cart", headers={"Authorization": f"Bearer {token}"}, timeout=TIMEOUT)
    return _error(response) if response.status_code >= 400 else response.json()


# ---------- Order tools (login needed) ----------

@mcp.tool()
def preview_order(ctx: Context) -> dict:
    """Preview the current cart and get a confirmation id. Must be shown to the user before placing an order."""
    token = require_token(ctx)
    response = httpx.post(
        f"{API}/api/orders/preview",
        headers={"Authorization": f"Bearer {token}"},
        timeout=TIMEOUT,
    )
    return _error(response) if response.status_code >= 400 else response.json()


@mcp.tool()
def place_order(ctx: Context, confirmation_id: str, extra_confirmed: bool = False) -> dict:
    """Place the order. Only works with a valid, unused, unexpired confirmation id from preview_order."""
    token = require_token(ctx)
    response = httpx.post(
        f"{API}/api/orders/place",
        headers={"Authorization": f"Bearer {token}"},
        json={"confirmation_id": confirmation_id, "extra_confirmed": extra_confirmed},
        timeout=TIMEOUT,
    )
    return _error(response) if response.status_code >= 400 else response.json()


@mcp.tool()
def track_order(ctx: Context, order_id: int) -> dict:
    """Get the current status of one of the user's orders."""
    token = require_token(ctx)
    response = httpx.get(
        f"{API}/api/orders/{order_id}",
        headers={"Authorization": f"Bearer {token}"},
        timeout=TIMEOUT,
    )
    return _error(response) if response.status_code >= 400 else response.json()


@mcp.tool()
def cancel_order(ctx: Context, order_id: int) -> dict:
    """Cancel an order that has not yet reached PREPARING."""
    token = require_token(ctx)
    response = httpx.post(
        f"{API}/api/orders/{order_id}/cancel",
        headers={"Authorization": f"Bearer {token}"},
        timeout=TIMEOUT,
    )
    return _error(response) if response.status_code >= 400 else response.json()


@mcp.custom_route("/health", methods=["GET"])
async def health(request):
    from starlette.responses import PlainTextResponse
    return PlainTextResponse("ok")
# Module-level ASGI app: uvicorn imports this directly
app = mcp.streamable_http_app()
app.add_middleware(BearerAuth)