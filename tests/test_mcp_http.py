"""End-to-end Streamable HTTP MCP smoke test against an isolated CI database."""
import asyncio
import json
import os

import httpx
import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

BASE_URL = os.getenv("TWIGGY_TEST_URL", "http://127.0.0.1:8000")
PROFILE = {"diet": "veg", "allergens": [], "city": "Pune", "budget": 5000}


def payload(result):
    assert not result.is_error, [getattr(c, "text", "") for c in result.content]
    structured = getattr(result, "structuredContent", None)
    if structured is not None:
        return structured
    for item in result.content:
        text = getattr(item, "text", "")
        if text:
            try:
                return json.loads(text)
            except (TypeError, ValueError):
                pass
    return None


def test_streamable_http_mcp_all_eight_tools_and_auth():
    async def scenario():
        async with httpx.AsyncClient(base_url=BASE_URL, timeout=30) as http:
            bad = await http.post("/mcp", json={})
            assert bad.status_code == 401

            token_response = await http.post("/api/eval/token", json=PROFILE)
            token_response.raise_for_status()
            token = token_response.json()["token"]
            headers = {"Authorization": f"Bearer {token}"}
            address = await http.put(
                "/api/address", headers=headers,
                json={"address": "CI Test Address, Pune"},
            )
            address.raise_for_status()

            async with httpx2.AsyncClient(
                headers=headers, timeout=httpx2.Timeout(30, read=300)
            ) as mcp_http:
                async with streamable_http_client(
                    url=f"{BASE_URL}/mcp", http_client=mcp_http
                ) as (read_stream, write_stream):
                    async with ClientSession(read_stream, write_stream) as session:
                        await session.initialize()
                        available = await session.list_tools()
                        names = {tool.name for tool in available.tools}
                        expected = {
                            "search_restaurants", "get_menu", "add_to_cart",
                            "view_cart", "preview_order", "place_order",
                            "track_order", "cancel_order",
                        }
                        assert expected <= names

                        found = payload(await session.call_tool(
                            "search_restaurants", {"dish": "dosa", "veg_only": True}
                        ))
                        assert found, "Expected at least one matching restaurant"
                        restaurant = found[0] if isinstance(found, list) else found
                        restaurant_id = restaurant["id"]
                        matches = restaurant.get("matches") or []
                        if not matches:
                            menu = payload(await session.call_tool(
                                "get_menu", {"restaurant_id": restaurant_id}
                            ))
                            matches = menu["dishes"]
                        dish = next((d for d in matches if d.get("veg_type") == "veg"), None)
                        assert dish, "Expected a vegetarian dish"

                        menu_result = payload(await session.call_tool(
                            "get_menu", {"restaurant_id": restaurant_id}
                        ))
                        assert menu_result and menu_result.get("dishes")
                        added = payload(await session.call_tool(
                            "add_to_cart", {"dish_id": dish["id"], "quantity": 1}
                        ))
                        assert added and added["items"]
                        viewed = payload(await session.call_tool("view_cart", {}))
                        assert viewed["items"]
                        preview = payload(await session.call_tool("preview_order", {}))
                        placed = payload(await session.call_tool(
                            "place_order", {"confirmation_id": preview["confirmation_id"]}
                        ))
                        order_id = placed["order_id"]
                        tracked = payload(await session.call_tool(
                            "track_order", {"order_id": order_id}
                        ))
                        assert tracked["order_id"] == order_id
                        cancelled = payload(await session.call_tool(
                            "cancel_order", {"order_id": order_id}
                        ))
                        assert cancelled["status"] == "CANCELLED"

    asyncio.run(scenario())
