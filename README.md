# Twiggy Genie

A food ordering backend that AI assistants can use over MCP, plus **Genie**, Twiggy's own chat agent that orders through the same MCP tools.

## Live links

Free Render tier: the first request after idle can take 30 to 60 seconds.

- Twiggy API and docs: https://twiggy-genie-1-010b.onrender.com/docs
- Genie chat page: https://twiggy-genie-1-010b.onrender.com/genie
- MCP endpoint: https://twiggy-mcp-l0bx.onrender.com/mcp (bearer token required)
- MCP health check (public): https://twiggy-mcp-l0bx.onrender.com/health

UptimeRobot checks the Twiggy `/docs` page and the MCP `/health` route every 5 minutes to keep the free services awake. `/health` is used instead of `/mcp` because `/mcp` returns 401 without a token, which monitors count as down.

Architecture and trade-offs are in [ARCHITECTURE.md](ARCHITECTURE.md).

## Setup (local)

Requirements: Python 3.11, a Postgres database (Neon free tier works), and a Gemini API key.

```
pip install -r requirements.txt
```

Create a `.env` file in the project folder. Never commit it:

```
DATABASE_URL=postgresql://...your connection string...
GEMINI_API_KEY=...your key...
```

Run the two servers in separate terminals:

```
python -m uvicorn main:app --port 8000
python mcp_server.py
```

On first start the app creates the tables and loads the 120 restaurants and 3,000 dishes from `data/`.

Environment variables used by the MCP server and Genie:
- `TWIGGY_API`: the Twiggy API URL (default `http://127.0.0.1:8000`)
- `MCP_URL`: the MCP endpoint Genie calls (default `http://127.0.0.1:8001/mcp`)

On Render, the Start Command for the MCP service is `uvicorn mcp_server:app --host 0.0.0.0 --port $PORT`, and the Twiggy service is `uvicorn main:app --host 0.0.0.0 --port $PORT`.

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

## Feature status

| Requirement | Status | Notes |
|---|---|---|
| M1 Auth and profile | Done | Sign-up form collects email, password, address, city, diet, allergens and default budget. Log in is a separate step. Log out returns the page to the signed-out state. Accounts persist on Neon. Each cart and order belongs to one user. |
| M2 Commerce API | Done | Search by city, cuisine, rating, veg, Jain, price and ETA. Menus, carts, and the order lifecycle (PLACED to DELIVERED) driven by a time-based simulator. Closed restaurants cannot take orders. |
| M3 MCP server | Done, partly verified | Nine tools, bearer-token auth on `/mcp`. Checked with the official Python MCP client against the live endpoint (see `m3_results.txt`). The MCP Inspector and Claude Desktop were not run. |
| M4 Genie agent | Done, with limits | Natural-language ordering through the MCP tools, multi-turn edits (remove and re-add), clarifying questions, preview before ordering, and confirmation only by the user's button. Searches the user's city, or the city named in the message. Typing while signed out gets a sign-up or log-in reply without calling the server. |
| M5 Guardrails | Done, in code, with gaps | Allergen and diet checks on the profile, the ₹2,000 confirmation rule, closed-restaurant block, and removal of restaurant descriptions at the MCP layer. Gaps are listed below. |
| M6 Evals | Done, last run before recent changes | `eval_run.py` runs 40 intents end to end. Results below. |
| G1 Streaming replies | Implemented, live check pending | `/api/genie/chat/stream` sends tool calls as they run and the reply word by word after Gemini finishes. The normal `/api/genie/chat` route is unchanged. |
| G2 Preference memory | Not done | |
| G3 Live tracking in chat | Not done | Tracking exists as an API and MCP tool, but nothing pushes updates to the chat. |

## Evaluation results

Run with `python eval_run.py` against the live backend. The script creates a fresh user per intent, sends the intent to Genie, then checks the real cart and reply against each rule in `intents.json`.

| Run | Task success | Constraint violations | Errors | Avg tool calls | Avg latency |
|---|---|---|---|---|---|
| Baseline (first run) | 32/40 (80%) | 0 | 0 | 5.95 | 16.7 s |
| Last measured run, after the tool-limit fix (before the city and Jain changes) | 39/40 (97.5%) | 0 | 0 | not recorded | not recorded |

Baseline failures: 3 intents ended with an empty cart, and 5 refusal intents got no refusal. Root cause: Genie hit the 6-round tool limit and returned a generic fallback message. The fix raised the limit to 8, told Genie to use at most 3 searches, and forces a plain-language reply when the limit is reached.

Last measured failure (in the 39/40 run): intent 2, "get me a light jain lunch". Genie searched Bengaluru instead of the user's city and reported no Jain options. A later change decides the city in code (a city named in the message wins, otherwise the user's profile city) and adds a Jain search filter. This was checked by hand with a Mumbai Jain user: Genie searched Mumbai and returned Jain restaurants.

**The full eval has not been re-run since this change, so 39/40 is the last measured score, not a current one.**

Scoring caveats: the refusal and clarifying-question checks use keyword matching, so they are approximate. Intents 9 and 40 showed high latency from cold starts and Gemini rate-limit retries.

## Known limits and known issues

- **Gemini free-tier quota.** Genie uses the Gemini API. Each chat makes several model calls, and the free tier limits requests per minute and per day. During testing, the project's daily limit was reached and the live chat returned `Gemini error 429`. The server shows this error in the chat rather than hiding it. Chat depends on that quota; the MCP tools, the cart, and the account pages do not.
- **Shared quota.** Free quota is per Google Cloud project. Testing and the eval used the same project's quota, so a demo late in the day may hit the limit.
- **ETA uses the city centre**, not the user's real address, because the app has no GPS. Travel time is straight-line distance from the city centre at 20 km/h, plus the shortest prep time among the matching dishes.
- **Allergen and diet rules are enforced on the profile.** If a user says "no peanuts" in chat but not in their profile, the server does not block it. Genie handles that through its instructions, not a server rule. A raw MCP client that states an allergen only in its prompt is not blocked either.
- **Budget is advisory.** `preview_order` returns `over_budget: true` and Genie warns the user, but the server does not refuse an order over budget. A client that ignores the flag can place it.
- **The ₹2,000 confirmation is client-controlled.** The server requires `extra_confirmed=true` for orders above ₹2,000, but it cannot tell whether a human approved it. Any client can set the flag.
- **Hidden instructions in restaurant data** are handled by removing the free-text `description` field at the MCP layer, so that field never reaches the model or an MCP client through these tools. This is data removal, not a test of whether the model ignores injected instructions.
- **Streaming (G1)** sends the reply word by word after Gemini finishes. The text is not generated token by token, so the stream looks typed but the model's response arrives all at once.
- **Free hosting** sleeps after inactivity, and Neon pauses. The first request after idle can take up to a minute.
- **Sign-up is token-based with a password.** There is no email verification or password reset.
- **Logging out** clears the page session only. Cart items are stored per user on the server, so they reappear after logging back in.
- **Search results are capped** at the first 5 restaurants returned to Genie.
- **Known failure in the eval (intent 2)** was a city-selection bug, fixed in code but not re-measured.

## Running the checks

```
python m3_check.py <token>      # MCP client check: nine tools and seven calls
python eval_run.py              # full eval over 40 intents; writes eval_results.md
```

`eval_results.json` and `eval_results.md` are generated outputs and are not committed.

## AI usage log

This project was built with an AI assistant (Claude) for drafting code, debugging, and designing tests. Every generated change was run against the live service, and the result was checked in the logs or responses before the next step. The main example: the eval script first used guessed rule names, and it was rewritten after reading the real format in `intents.json`.

## Project files

- `main.py`: API routes (M1 and M2)
- `db.py`: database schema and dataset loader (Neon Postgres)
- `mcp_server.py`: MCP server with nine tools, the `/health` route, and description removal (M3, M5)
- `genie.py`: Genie chat, streaming chat and confirm routes (M4, G1)
- `genie.html`: Genie chat page with sign-up, log-in and log-out
- `eval_run.py`: eval script (M6)
- `m3_check.py`: MCP client check (M3)
- `data/`: restaurants, dishes and intents dataset
- `README.md`, `ARCHITECTURE.md`: documentation