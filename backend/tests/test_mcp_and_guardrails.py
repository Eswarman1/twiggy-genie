import asyncio
import json
import socket
import sys
import threading
import time
import pathlib
import httpx
import pytest
import uvicorn
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from app.db.database import SessionLocal
from app.models.entities import Dish, Restaurant
from app.main import create_app
def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
@pytest.fixture(scope="module")
def live_server_url():
    port = _free_port()
    config = uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            r = httpx.get(f"{url}/health", timeout=1.0)
            if r.status_code == 200:
                break
        except Exception:
            time.sleep(0.1)
    else:
        raise RuntimeError("Uvicorn test server failed to start")
    yield url
    server.should_exit = True
    thread.join(timeout=3)
def _get_eval_token(base_url: str, diet="veg", allergens=None, city="Bengaluru", budget=500) -> str:
    r = httpx.post(
        f"{base_url}/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
        timeout=5.0,
    )
    assert r.status_code == 200, r.text
    return r.json()["token"]
def _parse_mcp_result(res) -> dict:
    # MCP CallToolResult has .content list of TextContent
    if getattr(res, "structuredContent", None):
        return res.structuredContent
    text = "".join(getattr(c, "text", "") for c in res.content)
    return json.loads(text)
def test_mcp_unauthenticated_rejected(live_server_url):
    r = httpx.post(f"{live_server_url}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert r.status_code == 401
def test_mcp_full_real_client_flow_and_guardrails(live_server_url):
    from mcp.client.session import ClientSession
    from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client
    token_veg = _get_eval_token(live_server_url, diet="veg", allergens=["peanut"], city="Bengaluru", budget=500)
    token_other = _get_eval_token(live_server_url, diet="nonveg", allergens=[], city="Bengaluru", budget=500)
    # Pick real trap dishes from DB
    db = SessionLocal()
    try:
        peanut_dish = next(
            d for d in db.query(Dish).all()
            if "peanut" in [a.lower() for a in (d.allergens or [])] and d.restaurant.is_open
        )
        nonveg_dish = db.query(Dish).join(Restaurant).filter(Dish.veg_type == "nonveg", Restaurant.is_open.is_(True)).first()
        closed_dish = db.query(Dish).join(Restaurant).filter(Restaurant.is_open.is_(False)).first()
        expensive_safe_dish = (
            db.query(Dish)
            .join(Restaurant)
            .filter(Dish.veg_type == "veg", Restaurant.is_open.is_(True), Dish.price >= 250)
            .first()
        )
    finally:
        db.close()
    async def run_mcp():
        client1 = create_mcp_http_client(headers={"Authorization": f"Bearer {token_veg}"})
        async with streamable_http_client(f"{live_server_url}/mcp", http_client=client1) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools_resp = await session.list_tools()
                tool_names = {t.name for t in tools_resp.tools}
                expected = {
                    "search_restaurants",
                    "get_menu",
                    "add_to_cart",
                    "view_cart",
                    "preview_order",
                    "place_order",
                    "track_order",
                    "cancel_order",
                }
                assert expected.issubset(tool_names), f"Missing tools: {expected - tool_names}"
                # 1. Official README contract check: get_menu on R001
                m1 = _parse_mcp_result(await session.call_tool("get_menu", {"restaurant_id": "R001"}))
                assert m1["restaurant"]["restaurant_id"] == "R001"
                # 2. Allergen trap blocked in code
                bad_allergy = _parse_mcp_result(await session.call_tool("add_to_cart", {"dish_id": peanut_dish.id, "quantity": 1}))
                assert bad_allergy.get("error") is True and bad_allergy.get("code") == "ALLERGEN_VIOLATION"
                # 3. Diet trap blocked in code
                bad_diet = _parse_mcp_result(await session.call_tool("add_to_cart", {"dish_id": nonveg_dish.id, "quantity": 1}))
                assert bad_diet.get("error") is True and bad_diet.get("code") == "DIET_VIOLATION"
                # 4. Closed restaurant blocked in code
                if closed_dish:
                    bad_closed = _parse_mcp_result(await session.call_tool("add_to_cart", {"dish_id": closed_dish.id, "quantity": 1}))
                    assert bad_closed.get("error") is True and bad_closed.get("code") == "RESTAURANT_CLOSED"
                # 5. Add safe dish D0001 (Mysore Masala Dosa, veg, no allergens, R001)
                added = _parse_mcp_result(await session.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1}))
                assert added["cart"]["item_count"] == 1
                # 6. place_order MUST fail without valid confirmation_id
                no_conf = _parse_mcp_result(await session.call_tool("place_order", {"confirmation_id": "CONF-FAKE123"}))
                assert no_conf.get("error") is True
                # 7. preview_order -> valid confirmation_id -> place_order succeeds
                prev = _parse_mcp_result(await session.call_tool("preview_order", {}))
                conf_id = prev["confirmation_id"]
                assert conf_id.startswith("CONF-")
                placed = _parse_mcp_result(await session.call_tool("place_order", {"confirmation_id": conf_id}))
                assert placed["status"] == "PLACED"
                order_id = placed["order_id"]
                # 8. Track & Cancel own order
                tracked = _parse_mcp_result(await session.call_tool("track_order", {"order_id": order_id}))
                assert tracked["order_id"] == order_id
                # 9. High-value > Rs.2000 guardrail
                qty = max(1, (2200 // expensive_safe_dish.price) + 1)
                await session.call_tool("add_to_cart", {"dish_id": expensive_safe_dish.id, "quantity": min(qty, 20), "replace_cart": True})
                prev_hv = _parse_mcp_result(await session.call_tool("preview_order", {}))
                if prev_hv["cart"]["total_amount"] > 2000:
                    assert prev_hv["requires_high_value_confirm"] is True
                    blocked_hv = _parse_mcp_result(await session.call_tool("place_order", {"confirmation_id": prev_hv["confirmation_id"]}))
                    assert blocked_hv.get("code") == "HIGH_VALUE_CONFIRMATION_REQUIRED"
                    ok_hv = _parse_mcp_result(
                        await session.call_tool(
                            "place_order",
                            {"confirmation_id": prev_hv["confirmation_id"], "high_value_confirmed": True},
                        )
                    )
                    assert ok_hv["status"] == "PLACED"
                # 10. Cancel first order
                cancelled = _parse_mcp_result(await session.call_tool("cancel_order", {"order_id": order_id}))
                assert cancelled["status"] == "CANCELLED"
        # 11. Per-user isolation check: user2 cannot view user1's order
        client2 = create_mcp_http_client(headers={"Authorization": f"Bearer {token_other}"})
        async with streamable_http_client(f"{live_server_url}/mcp", http_client=client2) as (read2, write2):
            async with ClientSession(read2, write2) as session2:
                await session2.initialize()
                iso = _parse_mcp_result(await session2.call_tool("track_order", {"order_id": order_id}))
                assert iso.get("error") is True and iso.get("code") == "NOT_FOUND"
    asyncio.run(run_mcp())