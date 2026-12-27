# Twiggy Genie

A food ordering backend that AI assistants can use over MCP, plus **Genie**, Twiggy's own chat agent that orders through the same MCP tools. Genie also has voice input, a 5-step order tracker, a "your usual restaurant" suggestion, and a change-item option in the cart.

## Live links

Free Render tier: the first request after idle can take 30 to 60 seconds.

- Welcome page (start here): https://twiggy-genie-1-010b.onrender.com/
- Genie chat page: https://twiggy-genie-1-010b.onrender.com/genie
- API docs: https://twiggy-genie-1-010b.onrender.com/docs
- MCP endpoint: https://twiggy-mcp-l0bx.onrender.com/mcp (bearer token required)
- MCP health check (public): https://twiggy-mcp-l0bx.onrender.com/health

UptimeRobot checks the Twiggy `/docs` page and the MCP `/health` route every 5 minutes to keep the free services awake. `/health` is used instead of `/mcp` because `/mcp` returns 401 without a token, which monitors count as down.

Architecture and trade-offs are in [ARCHITECTURE.md](ARCHITECTURE.md).

## Setup (local)

Requirements: Python 3.11, a Postgres database (Neon free tier works), and a model provider key (see "Model provider" below).

```
pip install -r requirements.txt
```

Create a `.env` file in the project folder. Never commit it:

```
DATABASE_URL=postgresql://...your connection string...
LLM_URL=https://generativelanguage.googleapis.com/v1beta/openai/chat/completions
LLM_MODEL=gemini-3.1-flash-lite
LLM_KEY=...your key...
```

Run the two servers in separate terminals:

```
python -m uvicorn main:app --port 8000
python mcp_server.py
```

On first start the app creates the tables and loads the 120 restaurants and 3,000 dishes from `data/`.

Environment variables:
- `TWIGGY_API`: the Twiggy API URL (default `http://127.0.0.1:8000`)
- `MCP_URL`: the MCP endpoint Genie calls (default `http://127.0.0.1:8001/mcp`)
- `LLM_URL`, `LLM_MODEL`, `LLM_KEY`: the model provider used by Genie

On Render, the Start Command for the MCP service is `uvicorn mcp_server:app --host 0.0.0.0 --port $PORT`, and the Twiggy service is `uvicorn main:app --host 0.0.0.0 --port $PORT`.

## Model provider

Genie talks to any OpenAI-compatible chat endpoint that supports tool calling. The provider is set in Render's Environment, not in code. The live site uses Google Gemini (`gemini-3.1-flash-lite`) through its OpenAI-compatible endpoint. Earlier versions used Groq, and the eval results below were recorded on Gemini.

Free tiers have per-minute and per-day token or request limits. When a limit is reached, Genie shows a plain message in the chat asking the user to wait and try again. The welcome page, accounts, cart, search, orders, suggestions and MCP tools do not depend on the model.

## Getting a test token

**Option A: sign up with email and password** (stored in Neon). On the Genie page, click **Sign up**, fill in the form, then log in with the same email and password. The same can be done through the API:

```
POST /api/signup
{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500,
 "address": "12 MG Road, Bengaluru", "email": "<your email>", "password": "<your password>"}
```

Returns `{"token": "..."}`. Log in later with `POST /api/login` using the same email and password.

**Option B: eval token** (used by the automated tests; no password):

```
POST /api/eval/token
{"diet": "veg" | "jain" | "eggetarian" | "nonveg", "allergens": [...], "city": "...", "budget": 500}
```

Returns `{"token": "..."}`. Send it as `Authorization: Bearer <token>`.

## Where each requirement is on the live site

- **Accounts (M1):** welcome page, then Get started, then Sign up at the bottom of the login box. Log out is the small button at the top right.
- **Search and filters (M2):** ask Genie "show me vegetarian restaurants with rating 4 or more, delivering within 30 minutes". The full filter set is also in `/docs` under `GET /api/restaurants`.
- **Order lifecycle (M2):** after **Confirm & order**, the **My orders** card shows a 5-segment bar: Placed, Accepted, Preparing, Out for delivery, Delivered. It refreshes every 15 seconds.
- **Closed restaurants (M2):** `POST /api/cart/items` with a dish from a closed restaurant, such as `D2251`, returns `restaurant is closed` in `/docs`.
- **Guardrails (M5):** allergen and diet checks, the ₹2,000 rule and the closed-restaurant block are enforced by the server.

## Feature status

| Requirement | Status | Notes |
|---|---|---|
| M1 Auth and profile | Done | Sign-up form collects email, password, address, city, diet, allergens and default budget. Log in is a separate step. Log out returns to the welcome page. Accounts persist on Neon. Each cart and order belongs to one user. |
| M2 Commerce API | Done | Search by city, cuisine, rating, veg, Jain, price and ETA. Menus, carts, and the order lifecycle (PLACED to DELIVERED) driven by a time-based simulator. Closed restaurants cannot take orders. |
| M3 MCP server | Done, partly verified | Nine tools, bearer-token auth on `/mcp`. Checked with the official Python MCP client against the live endpoint (see `m3_results.txt`). The MCP Inspector and Claude Desktop were not run. |
| M4 Genie agent | Done, with limits | Natural-language ordering through the MCP tools, multi-turn edits, clarifying questions, preview before ordering, and confirmation only by the user's button. Searches the user's city, or the city named in the message. Does not add items unless the message asks for it. Bulk removal ("remove everything") is handled in code. Single-item removal goes through the model and can be less reliable. |
| M5 Guardrails | Done, in code, with gaps | Allergen and diet checks on the profile, the ₹2,000 confirmation rule, closed-restaurant block, and removal of restaurant descriptions at the MCP layer. Gaps are listed below. |
| M6 Evals | Done, last run before recent changes | `eval_run.py` runs 40 intents end to end. Results below. |
| G1 Streaming replies | Done | `/api/genie/chat/stream` sends tool calls as they run and the reply word by word after the model finishes. The normal `/api/genie/chat` route is unchanged. |
| G2 Preference memory | Partly done | "Your usual" shows the user's most-ordered restaurant, and Genie suggests it when asked for something familiar. It does not remember dish-level preferences, because orders do not store their items. |
| G3 Live tracking in chat | Not done | Order status is shown in the **My orders** card, which refreshes every 15 seconds. The chat itself does not post status updates. |
| Bonus: time-of-day suggestions | Done | `/api/suggestions` suggests one dish each from different restaurants for breakfast, lunch, evening snack, dinner, or late night (IST). Respects the user's diet and allergens. |
| Bonus: voice ordering and Hinglish | Done (Chrome or Edge) | The mic opens a voice overlay that listens continuously until you press Close or Escape. Replies can be read aloud. English and Hindi recognition modes. Hinglish is understood by the model. |
| Bonus: 5-step order tracker | Done | Progress bar in the **My orders** card. Statuses are simulated, not from a real kitchen or rider. |
| Bonus: change item in cart | Done | The **Change item** button lists other dishes from open restaurants. The server still checks the diet and allergens on add. |

## Evaluation results

Run with `python eval_run.py` against the live backend. The script creates a fresh user per intent, sends the intent to Genie, then checks the real cart and reply against each rule in `intents.json`.

| Run | Model | Task success | Constraint violations | Errors |
|---|---|---|---|---|
| Baseline (first run) | Gemini 3.5 Flash Lite | 32/40 (80%) | 0 | 0 |
| Last measured run, after the tool-limit fix (before the city, Jain and later changes) | Gemini 3.5 Flash Lite | 39/40 (97.5%) | 0 | 0 |

The later changes (provider switch, schema changes, add and remove rules, reply formatting, and the model name change to `gemini-3.1-flash-lite`) have not been re-measured. The 39/40 figure is the last measured score, not a current one.

Baseline failures: 3 intents ended with an empty cart, and 5 refusal intents got no refusal. Root cause: Genie hit the 6-round tool limit and returned a generic fallback message. The fix raised the limit to 8, told Genie to use at most 3 searches, and forces a plain-language reply when the limit is reached.

Last measured failure (in the 39/40 run): intent 2, "get me a light jain lunch". Genie searched Bengaluru instead of the user's city and reported no Jain options. A later change decides the city in code (a city named in the message wins, otherwise the user's profile city) and adds a Jain search filter. This was checked by hand with a Mumbai Jain user: Genie searched Mumbai and returned Jain restaurants.

Scoring caveats: the refusal and clarifying-question checks use keyword matching, so they are approximate.

## Known limits and known issues

- **Model free-tier limits.** Chat depends on the model provider's free limits. Per-minute and per-day caps were reached during testing. The chat shows a plain message when this happens, and the rest of the app keeps working.
- **Shared quota.** Free quota is per Google Cloud project. Testing and demos use the same quota, so a demo late in the day may hit the daily limit. Models share a project's quota, so switching between 3.1 and 3.5 does not add capacity.
- **Single-item removal depends on the model.** Bulk removal is handled in code. Removing one named item goes through the model, which occasionally reports a removal that did not happen. The sidebar cart always shows the real contents.
- **Adding needs clear words.** Genie adds an item only when the message contains words such as "add", "order", "yes" or "ok". A message without them gets a question back instead.
- **ETA uses the city centre**, not the user's real address, because the app has no GPS. Travel time is straight-line distance from the city centre at 20 km/h, plus the shortest prep time among the matching dishes.
- **Allergen and diet rules are enforced on the profile.** If a user says "no peanuts" in chat but not in their profile, the server does not block it. Genie handles that through its instructions, not a server rule.
- **Budget is advisory.** `preview_order` returns `over_budget: true` and Genie warns the user, but the server does not refuse an order over budget.
- **The ₹2,000 confirmation is client-controlled.** The server requires `extra_confirmed=true` for orders above ₹2,000, but cannot tell whether a human approved it.
- **Hidden instructions in restaurant data** are handled by removing the free-text `description` field at the MCP layer. This is data removal, not a test of whether the model ignores injected instructions.
- **Streaming (G1)** sends the reply word by word after the model finishes. The text is not generated token by token.
- **Voice** works in Chrome and Edge only. Speech recognition runs in the browser's built-in service, not on Twiggy's server. Spoken replies use the device's voices.
- **Reply formatting** depends on the model following the format rule. If a reply does not, it appears as plain text.
- **Time-of-day suggestions** use a fixed keyword list per meal slot, so they are a simple heuristic.
- **Free hosting** sleeps after inactivity, and Neon pauses. The first request after idle can take up to a minute.
- **Sign-up is token-based with a password.** There is no email verification or password reset.
- **Logging out** clears the page session only. Cart items are stored per user on the server, so they reappear after logging back in.
- **Search results are capped** at the first 5 restaurants returned to Genie.

## Running the checks

```
python m3_check.py <token>      # MCP client check: nine tools and seven calls
python eval_run.py              # full eval over 40 intents; writes eval_results.md
```

`eval_results.json` and `eval_results.md` are generated outputs and are not committed.

## AI usage log

I used an AI assistant (Claude) for a few specific tasks in this project, not for the whole project:
- Drafting some of the backend and front-end code, such as the MCP call wrapper, the chat streaming loop and parts of the page layout.
- Debugging specific deployment errors from Render and PowerShell logs.
- Suggesting wording for parts of this README and the architecture notes.

I made the design decisions, chose the features and scope, wrote and rewrote parts of the code myself, and tested each change against the live service or the browser before moving on. Where the assistant's suggestions were wrong (for example an early free-tier reset time, a quota message that gave bad advice, and a README row that overstated a feature), I corrected them against the test results.

## Project files

- `main.py`: API routes (M1 and M2), welcome page at `/`
- `db.py`: database schema and dataset loader (Neon Postgres)
- `mcp_server.py`: MCP server with nine tools, the `/health` route, and description removal (M3, M5)
- `genie.py`: Genie chat, streaming chat, confirm and bulk-removal logic (M4, G1)
- `genie.html`: Genie chat page with sign-up, log-in, log-out, voice, orders, suggestions and change-item
- `landing.html`: welcome page
- `suggestions.py`: time-of-day suggestions, "your usual" and order status (bonus, G2)
- `eval_run.py`: eval script (M6)
- `m3_check.py`: MCP client check (M3)
- `data/`: restaurants, dishes and intents dataset
- `README.md`, `ARCHITECTURE.md`: documentation