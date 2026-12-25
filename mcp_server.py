import httpx
from mcp.server.fastmcp import FastMCP

API = "http://127.0.0.1:8000"
mcp = FastMCP("twiggy", port=8001)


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

if __name__ == "__main__":
    mcp.run(transport="streamable-http")