import os

import httpx
from mcp.server.fastmcp import Context, FastMCP
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

API = os.environ.get("TWIGGY_API", "http://127.0.0.1:8000")
PORT = int(os.environ.get("PORT", 8001))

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
            async with httpx.AsyncClient() as client:
                check = await client.get(f"{API}/api/me", headers={"Authorization": auth})
            if check.status_code != 200:
                return JSONResponse({"error": "invalid token"}, status_code=401)
        return await call_next(request)


@mcp.tool()
def search_restaurants(city: str | None = None) -> list[dict]:
    """Search Twiggy restaurants, optionally filtered by city."""
    params = {"city": city} if city else {}
    response = httpx.get(f"{API}/api/restaurants", params=params)
    response.raise_for_status()
    return response.json()


@mcp.tool()
def get_menu(restaurant_id: str) -> dict:
    """Get all dishes of one restaurant, with diet, allergen and price details."""
    response = httpx.get(f"{API}/api/restaurants/{restaurant_id}/menu")
    response.raise_for_status()
    return response.json()


@mcp.tool()
def add_to_cart(ctx: Context, dish_id: str, quantity: int = 1) -> dict:
    """Add a dish to the user's cart. Server checks diet, allergens and restaurant status."""
    token = require_token(ctx)
    response = httpx.post(
        f"{API}/api/cart/items",
        headers={"Authorization": f"Bearer {token}"},
        json={"dish_id": dish_id, "quantity": quantity},
    )
    if response.status_code >= 400:
        return {"error": response.json().get("detail", "failed")}
    return response.json()


@mcp.tool()
def preview_order(ctx: Context) -> dict:
    """Preview the current cart and get a confirmation id. Must be shown to the user before placing an order."""
    token = require_token(ctx)
    response = httpx.post(
        f"{API}/api/orders/preview",
        headers={"Authorization": f"Bearer {token}"},
    )
    if response.status_code >= 400:
        return {"error": response.json().get("detail", "failed")}
    return response.json()


@mcp.tool()
def place_order(ctx: Context, confirmation_id: str, extra_confirmed: bool = False) -> dict:
    """Place the order. Only works with a valid, unused, unexpired confirmation id from preview_order."""
    token = require_token(ctx)
    response = httpx.post(
        f"{API}/api/orders/place",
        headers={"Authorization": f"Bearer {token}"},
        json={"confirmation_id": confirmation_id, "extra_confirmed": extra_confirmed},
    )
    if response.status_code >= 400:
        return {"error": response.json().get("detail", "failed")}
    return response.json()


@mcp.tool()
def track_order(ctx: Context, order_id: int) -> dict:
    """Get the current status of one of the user's orders."""
    token = require_token(ctx)
    response = httpx.get(
        f"{API}/api/orders/{order_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    if response.status_code >= 400:
        return {"error": response.json().get("detail", "failed")}
    return response.json()


@mcp.tool()
def cancel_order(ctx: Context, order_id: int) -> dict:
    """Cancel an order that has not yet reached PREPARING."""
    token = require_token(ctx)
    response = httpx.post(
        f"{API}/api/orders/{order_id}/cancel",
        headers={"Authorization": f"Bearer {token}"},
    )
    if response.status_code >= 400:
        return {"error": response.json().get("detail", "failed")}
    return response.json()

@mcp.tool()
def remove_from_cart(ctx: Context, dish_id: str) -> dict:
    """Remove a dish from the user's cart."""
    token = require_token(ctx)
    response = httpx.delete(f"{API}/api/cart/items/{dish_id}", headers={"Authorization": f"Bearer {token}"})
    if response.status_code >= 400:
        return {"error": response.json().get("detail", "failed")}
    return response.json()


if __name__ == "__main__":
    import uvicorn

    app = mcp.streamable_http_app()
    app.add_middleware(BearerAuth)
    uvicorn.run(app, host="0.0.0.0", port=PORT)