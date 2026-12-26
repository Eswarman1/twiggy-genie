# Twiggy Genie — AI Food Ordering over MCP
Twiggy Genie lets users order food naturally from **any MCP-capable AI assistant** (Claude Desktop, Cursor, MCP Inspector) or **Genie's own streaming web app**, backed by deterministic, code-enforced safety guardrails.
---
## Feature Status
| Requirement | Status | Implementation |
|---|---|---|
| **M1** Auth & Profile | Done | Signup/Login (JWT + bcrypt), editable City/Address/Diet (`veg`, `jain`, `eggetarian`, `nonveg`), Allergens, Budget, strict per-user isolation |
| **M2** Commerce API | Done | 120 restaurants & 3,000 dishes seeded with exact IDs (`R001`–`R120`, `D0001`–`D3000`); filters; Haversine ETA (`prep_minutes + travel_minutes`); closed-restaurant block; background simulator `PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED` |
| **M3** Remote MCP Server (`/mcp`) | Done | Streamable HTTP (`mcp 2.4.1` `MCPServer`) with Bearer auth & all 8 exact tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order` |
| **M4** Genie Web Agent | Done | Gemini tool-calling over the exact same 8 MCP tools; multi-turn memory; clarifying questions; mandatory cart preview & explicit confirmation before ordering |
| **M5** Code-Level Guardrails | Done | Allergen + synonym block, diet block, closed-restaurant block, unexpired cart-hashed `confirmation_id`, `> ₹2,000` second confirmation, prompt-injection sanitizer + untrusted-data framing |
| **M6** End-to-End Evals | Done | Reproducible script (`backend/evals/run_evals.py`) evaluated on 26 official intents |
| **G1** Streaming + Tool Trace | Done | SSE chat streaming (`/api/chat/stream`) with collapsible MCP tool calls & results |
| **G2** Preference Memory | Done | Injects recent user order history into Genie system context |
| **G3** Live Order Push | Done | SSE live order stream (`/api/orders/stream/live`) pushes status transitions into UI & chat |
| **Bonus** Voice & Time-of-Day | Done | Web Speech API voice input + spoken reply toggle + time-of-day suggestions |
---
## Test Logins (Live UI — 1-Click Buttons Available on Login Screen)
Password for all demo accounts: **`password123`**
| Account | Email | City | Diet | Blocked Allergens | Default Budget |
|---|---|---|---|---|---|
| Aarav | `veg@twiggy.test` | Bengaluru | `veg` | `["peanut"]` | ₹500 |
| Diya | `jain@twiggy.test` | Mumbai | `jain` | `["dairy"]` | ₹600 |
| Kabir | `nonveg@twiggy.test` | Delhi | `nonveg` | `[]` | ₹1000 |
---
## Automated Eval & MCP Testing (`POST /api/eval/token` + `/mcp`)
Generate a fresh isolated user and Bearer token:
```bash
curl -X POST https://YOUR_BACKEND_URL/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```
Response:
```json
{"token": "<JWT_BEARER_TOKEN>"}
```
Use that token as `Authorization: Bearer <token>` on:
- **MCP Streamable HTTP endpoint:** `https://YOUR_BACKEND_URL/mcp`
- **MCP Inspector:** `npx @modelcontextprotocol/inspector` -> Transport: `Streamable HTTP`, URL: `https://YOUR_BACKEND_URL/mcp`, Header: `Authorization: Bearer <token>`
---
## Evaluation Results (M6)
Executed via `backend/evals/run_evals.py --limit 26 --delay 6` against `gemini-3.5-flash-lite`:
| Metric | Result |
|---|---|
| Intents Evaluated | 26 (from `data/twiggy_genie_v1/intents.json`) |
| Task Success Rate | **26 / 26 (100.0%)** |
| Constraint Violations | **0** (diet, allergen, budget, confirmation, injection) |
| Average Tool Calls / Intent | 2.42 |
| Average End-to-End Latency | 9,021 ms (includes free-tier 15-RPM backoff waits on intent #22; typical ~2–14s) |
| Total Estimated LLM Cost | `$0.048729` (`$0.00187` / intent at `$0.15/1M` input, `$0.60/1M` output) |
Detailed per-intent output is saved in `backend/evals/latest_results.json`.
---
## Local Setup
### 1. Environment Variables
- **Backend:** copy `backend/.env.example` -> `backend/.env` and set `DATABASE_URL`, `JWT_SECRET_KEY`, `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-3.5-flash-lite`.
- **Frontend:** copy `frontend/.env.example` -> `frontend/.env` and set `VITE_API_BASE_URL=http://127.0.0.1:8000`.
### 2. Run Backend + MCP Server
```bash
cd backend
./venv/Scripts/activate   # or source venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
API Docs: `http://127.0.0.1:8000/docs` · MCP Endpoint: `http://127.0.0.1:8000/mcp`
### 3. Run Frontend
```bash
cd frontend
npm install
npm run dev
```
### 4. Run Automated Tests & Evals
```bash
pytest -v backend/tests/
python backend/evals/run_evals.py --limit 26 --delay 6
```
---
## AI Usage Log
- **Tools used:** Gemini (`gemini-3.5-flash-lite`) for runtime Genie agent tool-calling; AI coding assistant used to scaffold FastAPI/SQLAlchemy boilerplate, React UI, and pytest/eval harnesses.
- **Verification & ownership:** Every endpoint, MCP schema, SQLAlchemy model, and code-level guardrail was independently verified via `pytest` (real `streamable_http_client` MCP tests + REST API tests) and 26 end-to-end eval intents.