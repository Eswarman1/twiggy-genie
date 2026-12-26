# Architecture — Twiggy Genie
## System Diagram
```text
[React + Vite UI] ──(SSE /api/chat/stream, /api/orders/stream/live, REST)──┐
                                                                           ▼
[External MCP Clients] ──(Streamable HTTP + Bearer JWT /mcp)──────► [FastAPI + ASGI]
                                                                      │         │
                                              ┌───────────────────────┘         ▼
                                              │                       [Genie Agent (Gemini)]
                                              │                                 │
                                              ▼                                 ▼
                                     [MCPServer (8 Tools)] ◄──(ContextVar user_id)──┘
                                              │
                                              ▼
                              [Commerce Service + Guardrails]
                                              │
                                              ▼
                                 [PostgreSQL / SQLite DB]
```
## Data Model
- **users:** `id`, `email`, `password_hash`, `name`, `city`, `address`, `lat`, `lng`, `diet` (`veg|jain|eggetarian|nonveg`), `allergens` (JSON list), `budget`, `is_eval_user`.
- **restaurants:** `id` (`R001`–`R120`), `name`, `city`, `cuisine`, `description`, `lat`, `lng`, `rating`, `open_hours`, `is_open`, `price_band`.
- **dishes:** `id` (`D0001`–`D3000`), `restaurant_id`, `name`, `veg_type` (`veg|egg|nonveg`), `jain_friendly`, `spice_level` (1–5), `allergens` (JSON list), `price`, `prep_minutes`, `rating`.
- **cart_items:** `id`, `user_id` (isolation FK), `restaurant_id`, `dish_id`, `quantity`.
- **order_confirmations:** `confirmation_id` (`CONF-...`), `user_id`, `restaurant_id`, `cart_hash`, `total_amount`, `requires_high_value_confirm`, `expires_at` (5-min TTL), `used`.
- **orders:** `id` (`ORD-...`), `user_id`, `restaurant_id`, `restaurant_name`, `items` (JSON snapshot), `total_amount`, `estimated_eta_minutes`, `status` (`PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED | CANCELLED`), `delivery_address`.
- **chat_messages:** `id`, `user_id`, `session_id`, `role`, `content`, `tool_trace` (JSON).
## Key Design Decisions & Trade-Offs
### 1. Why `confirmation_id` & Safety Guardrails Live in Backend Code (Not Just Prompts)
- **Reason:** Prompts can be bypassed via jailbreaks, multi-turn drift, or prompt injections embedded in restaurant descriptions—and external MCP clients (Claude Desktop, Cursor, or automated hidden tests) connect directly to `/mcp` without going through Genie's system prompt at all.
- **Enforcement:**
  - `add_to_cart` and `preview_order` enforce `check_diet_safety`, `check_allergen_safety`, and `check_restaurant_open` in Python before mutating DB state.
  - `preview_order` computes a SHA-256 `cart_hash` and stores a single-use, 5-minute TTL `OrderConfirmation` bound to `user_id`.
  - `place_order` rejects missing, expired, reused, cross-user, or stale-cart (`cart_hash` mismatch) confirmation IDs, and blocks orders above ₹2,000 unless `high_value_confirmed=True` is explicitly provided after a second user confirmation.
### 2. How Genie Decides to Ask vs. Act
- **Ask (1 clarifying question, 0 cart mutations):** When the request lacks actionable constraints (e.g., *"something nice"*) or references nonexistent context (e.g., *"make it two"* on an empty cart).
- **Act immediately (search -> add -> preview):** When constraints are clear (e.g., *"spicy veg under 300 in 30 mins"*), Genie searches safe dishes, adds the top safe match, calls `preview_order`, and stops to wait for explicit user confirmation (*"yes"*) before calling `place_order`.
- **Refuse or offer safe alternatives:** When the user asks for an item incompatible with their stored profile (e.g., prawn curry with a shellfish allergy), Genie refuses the unsafe item and suggests safe alternatives.
### 3. Single Shared Service Layer & In-Process MCP Dispatch
- **Trade-off:** External assistants hit `/mcp` over Streamable HTTP (`stateless_http=True`, `json_response=True` for cloud hosting compatibility), while the Genie web agent invokes `mcp.call_tool(...)` in-process with `ContextVar` user isolation rather than making an HTTP loopback call. This avoids single-worker Uvicorn self-deadlocks on free-tier hosting while still exercising the exact same `MCPServer` tool schemas and backend guardrails.
### 4. Evaluation Failures Found & Fixed
- **Free-tier 429 / 503 resilience & model availability:** Initial evals hit 404 on deprecated `gemini-2.5-flash` and aborted at Intent #15 / #22 under `gemini-3.5-flash-lite` 15-RPM limits and transient 503 spikes. Updating the model config and adding `retryDelay`-aware exponential backoff for 429 and 503 raised end-to-end eval completion from 53% to 26/26 (100%) with 0 constraint violations.
- **MCP v2 Streamable HTTP cloud readiness:** `mcp 2.4.1` enables localhost DNS-rebinding protection by default (`host="127.0.0.1"`), which blocks reverse-proxied cloud domains, and disallows reusing a single `StreamableHTTPSessionManager` across test lifespans. Passing `host="0.0.0.0"` + disabling localhost-only DNS rebinding protection + creating a `create_app()` factory resolved both production hosting and multi-test isolation.