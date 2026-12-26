# Twiggy Genie

A food ordering backend that AI assistants can use over MCP, plus **Genie**, Twiggy's own chat agent that orders through the same MCP tools.

Live links (free Render tier; the first request after idle can take 30 to 60 seconds):
- Twiggy API and docs: https://twiggy-genie-1-010b.onrender.com/docs
- Genie chat page: https://twiggy-genie-1-010b.onrender.com/genie
- MCP endpoint: https://twiggy-mcp-l0bx.onrender.com/mcp (bearer token required)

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

## Getting a test token

**Option A: sign up with email and password** (stored in Neon):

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
| M1 Auth and profile | Done | Email and password sign-up and login. Profile has address, diet, allergens, budget. Each cart and order belongs to one user. Accounts persist on Neon. |
| M2 Commerce API | Done | Search by city, cuisine, rating, veg, Jain, price and ETA. Menus, carts, and the order lifecycle (PLACED to DELIVERED) driven by a time-based simulator. Closed restaurants cannot take orders. |
| M3 MCP server | Done, partly verified | Nine tools, bearer-token auth on `/mcp`. Checked with the official Python MCP client against the live endpoint (see `m3_results.txt`). The MCP Inspector and Claude Desktop were not run. |
| M4 Genie agent | Done, with limits | Natural-language ordering through the MCP tools, multi-turn edits (remove and re-add), clarifying questions, preview before ordering, and confirmation only by the user's button. |
| M5 Guardrails | Done, in code | Allergen and diet checks, the ₹2,000 confirmation rule, closed-restaurant block, and removal of restaurant descriptions at the MCP layer. |
| M6 Evals | Done | `eval_run.py` runs 40 intents end to end. Results below. |
| G1 Streaming replies | Not done | |
| G2 Preference memory | Not done | |
| G3 Live tracking in chat | Not done | |

## Evaluation results

Run with `python eval_run.py` against the live backend. The script creates a fresh user per intent, sends the intent to Genie, then checks the real cart and reply against each rule in `intents.json`.

| Run | Task success | Constraint violations | Errors | Avg tool calls | Avg latency |
|---|---|---|---|---|---|
| Baseline (first run) | 32/40 (80%) | 0 | 0 | 5.95 | 16.7 s |
| Last measured run, after the tool-limit fix (before the city and Jain changes) | 39/40 (97.5%) | 0 | 0 | not recorded | not recorded |

Baseline failures: 3 intents ended with an empty cart, and 5 refusal intents got no refusal. Root cause: Genie hit the 6-round tool limit and returned a generic fallback message. The fix raised the limit to 8, told Genie to use at most 3 searches, and forces a plain-language reply when the limit is reached.

Last measured failure (in the 39/40 run): intent 2, "get me a light jain lunch". Genie searched Bengaluru instead of the user's city and reported no Jain options. A later change decides the city in code (a city named in the message wins, otherwise the user's profile city) and adds a Jain search filter. This was checked by hand with a Mumbai Jain user: Genie searched Mumbai and returned Jain restaurants. **The full eval has not been re-run since this change, so 39/40 is the last measured score, not a current one.**

Scoring caveats: the refusal and clarifying-question checks use keyword matching, so they are approximate. Intents 9 and 40 showed high latency from cold starts and Gemini rate-limit retries.

## Known limits

- **ETA uses the city centre**, not the user's real address, because the app has no GPS. Travel time is straight-line distance from the city centre at 20 km/h, plus the shortest prep time among the matching dishes.
- **Allergen and diet rules are enforced on the profile.** If a user says "no peanuts" in chat but not in their profile, the server does not block it. Genie handles that through its instructions, not a server rule.
- **Hidden instructions in restaurant data** are handled by removing the free-text `description` field at the MCP layer, so that field never reaches the model through MCP. Genie also removes it. This is data removal, not a test of whether the model ignores injected instructions.
- **The budget warning** is shown in the preview and explained by Genie. The server enforces only the ₹2,000 confirmation.
- **Free hosting** sleeps after inactivity, and Neon pauses. The first request after idle can take up to a minute.
- **Gemini free tier** has per-minute limits. The eval waits and retries on rate-limit errors.
- **Sign-up is token-based with a password.** There is no email verification or password reset.
- **The address** is one free-text field.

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
- `mcp_server.py`: MCP server with nine tools (M3, description removal for M5)
- `genie.py`: Genie chat and confirm routes (M4)
- `genie.html`: Genie chat page
- `eval_run.py`: eval script (M6)
- `m3_check.py`: MCP client check (M3)
- `data/`: restaurants, dishes and intents dataset