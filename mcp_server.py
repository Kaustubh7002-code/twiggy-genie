import httpx
from mcp.server.fastmcp import FastMCP
import os


API = os.environ.get("TWIGGY_API", "http://127.0.0.1:8000")
mcp = FastMCP("twiggy", host="0.0.0.0", port=int(os.environ.get("PORT", 8001)))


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
def add_to_cart(token: str, dish_id: str, quantity: int = 1) -> dict:
    """Add a dish to the user's cart. Server checks diet, allergens and restaurant status."""
    response = httpx.post(
        f"{API}/api/cart/items",
        headers={"Authorization": f"Bearer {token}"},
        json={"dish_id": dish_id, "quantity": quantity},
    )
    if response.status_code >= 400:
        return {"error": response.json().get("detail", "failed")}
    return response.json()


@mcp.tool()
def preview_order(token: str) -> dict:
    """Preview the current cart and get a confirmation id. Must be shown to the user before placing an order."""
    response = httpx.post(
        f"{API}/api/orders/preview",
        headers={"Authorization": f"Bearer {token}"},
    )
    if response.status_code >= 400:
        return {"error": response.json().get("detail", "failed")}
    return response.json()


@mcp.tool()
def place_order(token: str, confirmation_id: str, extra_confirmed: bool = False) -> dict:
    """Place the order. Only works with a valid, unused, unexpired confirmation id from preview_order."""
    response = httpx.post(
        f"{API}/api/orders/place",
        headers={"Authorization": f"Bearer {token}"},
        json={"confirmation_id": confirmation_id, "extra_confirmed": extra_confirmed},
    )
    if response.status_code >= 400:
        return {"error": response.json().get("detail", "failed")}
    return response.json()

@mcp.tool()
def track_order(token: str, order_id: int) -> dict:
    """Get the current status of one of the user's orders."""
    response = httpx.get(
        f"{API}/api/orders/{order_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    if response.status_code >= 400:
        return {"error": response.json().get("detail", "failed")}
    return response.json()


@mcp.tool()
def cancel_order(token: str, order_id: int) -> dict:
    """Cancel an order that has not yet reached PREPARING."""
    response = httpx.post(
        f"{API}/api/orders/{order_id}/cancel",
        headers={"Authorization": f"Bearer {token}"},
    )
    if response.status_code >= 400:
        return {"error": response.json().get("detail", "failed")}
    return response.json()

if __name__ == "__main__":
    mcp.run(transport="streamable-http")