import sys
import httpx

URL = "http://127.0.0.1:8001/mcp"
token = sys.argv[1]
headers = {
    "Authorization": f"Bearer {token}",
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}

with httpx.Client(timeout=20) as client:
    init = client.post(URL, headers=headers, json={
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                   "clientInfo": {"name": "test", "version": "1.0"}},
    })
    headers["mcp-session-id"] = init.headers["mcp-session-id"]

    client.post(URL, headers=headers, json={"jsonrpc": "2.0", "method": "notifications/initialized"})

    result = client.post(URL, headers=headers, json={
        "jsonrpc": "2.0", "id": 2, "method": "tools/call",
        "params": {"name": "add_to_cart", "arguments": {"dish_id": "D0001", "quantity": 1}},
    })
    print(result.text)