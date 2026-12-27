# Architecture

## Components

1. **Twiggy Commerce API** (`main.py`, `db.py`): a FastAPI app over Postgres (Neon). It stores users, restaurants, dishes, carts, confirmations and orders. The business rules are enforced here.
2. **Twiggy MCP server** (`mcp_server.py`): a Streamable HTTP MCP endpoint at `/mcp` with nine tools. Each tool calls the Commerce API using the caller's bearer token. A middleware calls `/api/me` on every `/mcp` request to check the token before any tool runs.
3. **Genie** (`genie.py`, `genie.html`): a chat agent. It sends the conversation and the tool list to the configured model, runs each tool call through the MCP server, and streams the trace and reply to the page. Genie does not query the database directly.
4. **Suggestions, usual and order status** (`suggestions.py`): read-only routes used by the page for time-of-day suggestions, the user's most-ordered restaurant, and the order list behind the progress bar.

```
User chat ─▶ Genie (model with tool calling) ─▶ MCP server (/mcp, bearer auth) ─▶ Commerce API ─▶ Postgres
                                                    ▲
                           External AI client ──────┘  (same tools, same server rules)
```

## Data model

- `restaurants(id, name, city, cuisine, description, lat, lng, rating, open_hours, is_open, price_band)`
- `dishes(id, restaurant_id, name, veg_type, jain_friendly, spice_level, allergens, price, prep_minutes, rating)`
- `users(id, token, email, password_hash, diet, allergens, city, budget, address)`
- `cart_items(id, user_id, dish_id, quantity)`
- `confirmations(id, user_id, restaurant_id, total, expires_at, used)`
- `orders(id, user_id, restaurant_id, total, status, created_at)`

Carts, confirmations and orders each store a `user_id`. Every route resolves the user from the token before reading or changing those rows.

## Where the rules live

| Rule | Enforced in | Notes |
|---|---|---|
| Diet (veg, eggetarian, Jain, nonveg) | `dish_problem()` in `main.py`, called by `add_to_cart` | Checked on the server against the dish's `veg_type` and `jain_friendly`. |
| Allergens from the profile | `dish_problem()` in `main.py` | Checked against the user's stored allergen list only. |
| Closed restaurants | `add_to_cart` and `preview_order` | The server refuses items from closed restaurants. |
| One restaurant per cart | `add_to_cart` | A second restaurant's dish is refused while the cart has items from another. |
| Confirmation before order | `preview_order` creates a random id with a 300-second expiry. `place_order` requires an unused, unexpired id that belongs to the same user. | The model can preview but cannot place an order. The "yes" comes from the user's button on the Genie page. |
| ₹2,000 limit | `preview_order` sets `needs_extra_confirmation`; `place_order` refuses unless `extra_confirmed` is true | Enforced by the server, not only by the prompt. |
| Add only when asked | `run_tool` in `genie.py` refuses `add_to_cart` unless the current message contains an add-type word | Decided from the current message only, so an old "yes" cannot trigger an add later. |
| Bulk removal | `_chat_steps` in `genie.py` empties the cart in code | The model is skipped for "remove everything" and for a short "yes" right after Genie asked about removing. |
| Restaurant descriptions (possible injected text) | `_strip_untrusted()` in `mcp_server.py`, and the `get_menu` branch of `run_tool` in `genie.py` | Removes the field so it never reaches the model through these tools. This is data removal, not a test of whether the model ignores injected text. |

## Key decisions and trade-offs

- **Confirmation ids are stored in the database**, not signed tokens. Single use and ownership are easy to check, at the cost of one table.
- **The MCP server checks the token on every request** by calling `/api/me`. This adds one internal request per MCP call. It was chosen for simplicity, and it means a deleted or invalid token stops working immediately.
- **Genie uses the MCP server, not the database.** An external MCP client gets the same rules as Genie.
- **The city is chosen in code.** A city named in the message is used if there is one; otherwise the user's profile city. The model is not trusted to pick the city.
- **Some rules are in code, not the prompt.** Adding an item needs an add-type word in the current message, and bulk removal empties the cart in code. The prompt asks for the same behaviour, but a model can ignore a prompt, so the server-side checks matter more.
- **The model is configurable.** The provider, model and key are read from `LLM_URL`, `LLM_MODEL` and `LLM_KEY`. Switching provider needs no code change. Groq and Gemini have both been used.
- **Tool-call budget.** Genie may run up to 8 tool rounds, is told to use at most 3 searches, and gets one final call with no tools if the limit is reached.
- **Reply shape.** The model is asked to write dish lists as `Item | Hotel | ₹price`, and the page turns those lines into a table. Replies that do not follow the format are shown as plain text.
- **Change item** in the sidebar adds the new dish before removing the old one, so a refused add leaves the original item in place.
- **ETA is an estimate.** Travel time is the straight-line distance from the city centre at 20 km/h, plus prep time. There is no route or traffic data.
- **Free hosting.** Two Render web services and one Neon database. Cold starts are slow. The database moved from SQLite, which was reset on every restart, to Neon so accounts persist.

## Failure handling

- If the MCP server is asleep or unreachable, Genie's tool call returns an error object and the chat continues instead of crashing.
- If the model provider's free limit is reached, Genie returns a plain message asking the user to wait and try again. The rest of the app keeps working.
- If the Twiggy backend times out during the MCP token check, the middleware returns 503 with a "waking up, retry" message.
- The "your usual" lookup returns nothing on failure, so the chat still works without it.
- The eval script waits and retries model calls that return rate-limit errors.

## Not in this version

- Live order tracking pushed into the chat (G3). The status appears in the My orders card instead.
- Dish-level preference memory. Orders do not store their items yet.
- Real geolocation, payments, restaurant-side order handling, and email verification.
- Automated unit tests. Testing is the live checks (`m3_check.py`, the guardrail calls, browser checks) and the eval.