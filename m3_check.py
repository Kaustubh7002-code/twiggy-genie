import asyncio
import sys

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

URL = "https://twiggy-mcp-l0bx.onrender.com/mcp"
TOKEN = sys.argv[1]

CALLS = [
    ("search_restaurants", {"city": "Bengaluru", "max_eta": 30}),
    ("get_menu", {"restaurant_id": "R073"}),
    ("add_to_cart", {"dish_id": "D0009"}),
    ("view_cart", {}),
    ("preview_order", {}),
    ("place_order", {"confirmation_id": "fake123"}),
    ("remove_from_cart", {"dish_id": "D0009"}),
]


async def main():
    headers = {"Authorization": f"Bearer {TOKEN}"}
    async with streamablehttp_client(URL, headers=headers) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            print("TOOLS:", [t.name for t in tools.tools])
            for name, args in CALLS:
                result = await session.call_tool(name, args)
                text = result.content[0].text if result.content else str(result)
                print(f"\n== {name} {args} ==")
                print(text[:300])


asyncio.run(main())