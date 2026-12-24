"""End-to-end MCP protocol tests against the actual Streamable HTTP ASGI app.

These tests exercise MCP initialization, tool discovery, bearer authentication,
and user-scoped tool execution through an MCP client (not direct Python calls).
"""
import asyncio
import os
import secrets

os.environ.setdefault("DATABASE_URL", "sqlite:///./test-mcp.db")

import httpx2
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from app.accounts import Address
from app.auth import digest
from app.db import Base, SessionLocal, engine
from app.mcp_server import mcp, mcp_app
from app.models import CartItem, Dish, Restaurant, User


@pytest.fixture(autouse=True)
def create_tables():
    Base.metadata.create_all(engine)


def make_mcp_user(label):
    suffix = secrets.token_hex(4)
    token = f"mcp-test-{suffix}"
    with SessionLocal() as session:
        user = User(
            email=None, password_hash=None, token_hash=digest(token),
            diet="veg", allergens=[], city="Kolkata", lat=22.57, lng=88.36,
            budget=500,
        )
        restaurant = Restaurant(
            id=f"MCP-R-{label}-{suffix}", name=f"{label} Kitchen",
            city="Kolkata", cuisine="Indian", description="",
            lat=22.57, lng=88.36, rating=4.5,
            open_hours="00:00-23:59", is_open=True, price_band=1,
        )
        dish = Dish(
            id=f"MCP-D-{label}-{suffix}", restaurant_id=restaurant.id,
            name=f"{label} Paneer Roll", veg_type="veg",
            jain_friendly=True, spice_level=1, allergens=[],
            price=120, prep_minutes=10, rating=4.5,
        )
        session.add_all([user, restaurant, dish])
        session.flush()
        session.add(Address(user_id=user.id, line="Test Address, Kolkata"))
        session.commit()
        return token, dish.id


async def open_mcp_client(token=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    http = httpx2.AsyncClient(
        base_url="http://test",
        headers=headers,
        transport=httpx2.ASGITransport(app=mcp_app),
        timeout=20,
    )
    client_context = Client(streamable_http_client("http://test/mcp", http_client=http))
    client = await client_context.__aenter__()
    return http, client_context, client


def test_mcp_requires_bearer_authentication():
    async def scenario():
        async with httpx2.AsyncClient(
            base_url="http://test",
            transport=httpx2.ASGITransport(app=mcp_app),
        ) as http:
            response = await http.get("/mcp")
            assert response.status_code == 401

    asyncio.run(scenario())


def test_mcp_client_discovers_all_eight_tools_and_executes_user_scoped_cart():
    async def scenario():
        token_a, dish_a = make_mcp_user("A")
        token_b, _ = make_mcp_user("B")

        async with mcp.session_manager.run():
            http_a, context_a, client_a = await open_mcp_client(token_a)
            http_b, context_b, client_b = await open_mcp_client(token_b)
            try:
                tools = await client_a.list_tools()
                names = {tool.name for tool in tools.tools}
                assert names == {
                    "search_restaurants", "get_menu", "add_to_cart", "view_cart",
                    "preview_order", "place_order", "track_order", "cancel_order",
                }

                added = await client_a.call_tool(
                    "add_to_cart", {"dish_id": dish_a, "quantity": 2}
                )
                assert not added.is_error

                own_cart = await client_a.call_tool("view_cart", {})
                other_cart = await client_b.call_tool("view_cart", {})
                assert not own_cart.is_error
                assert not other_cart.is_error

                own_data = own_cart.structured_content or {}
                other_data = other_cart.structured_content or {}
                # Typed MCP outputs are returned under "result" by the SDK.
                own_payload = own_data.get("result", own_data)
                other_payload = other_data.get("result", other_data)
                assert any(
                    item.get("dish_id") == dish_a and item.get("quantity") == 2
                    for item in own_payload.get("items", [])
                )
                assert other_payload.get("items", []) == []
            finally:
                await context_a.__aexit__(None, None, None)
                await http_a.aclose()
                await context_b.__aexit__(None, None, None)
                await http_b.aclose()

    asyncio.run(scenario())


def test_mcp_rejects_invalid_bearer_token():
    async def scenario():
        async with mcp.session_manager.run():
            http, context, client = await open_mcp_client("not-a-real-token")
            try:
                with pytest.raises(Exception):
                    await client.list_tools()
            finally:
                await context.__aexit__(None, None, None)
                await http.aclose()

    asyncio.run(scenario())
