"""Deterministic multi-turn tests for the Genie conversation orchestrator.

The LLM is scripted so CI tests the real turn() state machine and MCP tool boundary
without depending on a live model provider or nondeterministic model wording.
"""
import asyncio
import json
from types import SimpleNamespace

from app import agent


def tc(name, args, call_id="call-1"):
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(args)},
    }


def text_reply(content):
    return {"content": content, "tool_calls": None, "_usage": {}}


class FakeMCP:
    def __init__(self):
        self.cart = {}
        self.calls = []
        self.order_placed = False
        self.confirmation_count = 0

    async def list_tools(self):
        return SimpleNamespace(tools=[])

    async def call_tool(self, name, args):
        self.calls.append((name, dict(args)))
        if name == "add_to_cart":
            dish_id, delta = args["dish_id"], args.get("quantity", 1)
            current = self.cart.get(dish_id, 0)
            updated = current + delta
            if updated <= 0:
                self.cart.pop(dish_id, None)
            else:
                self.cart[dish_id] = updated
            data = self.summary()
        elif name == "search_restaurants":
            data = {"result": []}
        elif name == "preview_order":
            self.confirmation_count += 1
            data = {
                **self.summary(),
                "confirmation_id": f"confirmation-{self.confirmation_count}",
                "needs_large_order_confirmation": False,
            }
        elif name == "place_order":
            self.order_placed = True
            data = {"order_id": 123, "status": "PLACED"}
        elif name == "view_cart":
            data = self.summary()
        else:
            data = {}
        return SimpleNamespace(is_error=False, structured_content=data, content=[])

    def summary(self):
        items = []
        for dish_id, quantity in self.cart.items():
            items.append({
                "dish_id": dish_id,
                "name": {"paneer-tikka": "Paneer Tikka",
                         "veg-biryani": "Vegetable Biryani"}.get(dish_id, dish_id),
                "quantity": quantity,
                "price": 150,
            })
        return {
            "restaurant_id": "restaurant-1" if items else None,
            "items": items,
            "total": sum(item["price"] * item["quantity"] for item in items),
            "eta_minutes": 25,
            "over_budget": False,
        }


def run_turn(mcp, message, history=None, pending=None):
    return asyncio.run(agent.turn(
        mcp,
        SimpleNamespace(message=message, history=history or [], pending=pending),
    ))


def install_script(monkeypatch, responses, observed=None):
    queue = list(responses)

    async def scripted_llm(messages, tools):
        if observed is not None:
            observed.append(messages)
        assert queue, "The agent made an unexpected extra model request"
        return queue.pop(0)

    monkeypatch.setattr(agent, "llm", scripted_llm)
    return queue


def test_conversation_can_replace_an_item_after_adding_it(monkeypatch):
    mcp = FakeMCP()
    install_script(monkeypatch, [
        {"tool_calls": [tc("add_to_cart", {"dish_id": "paneer-tikka", "quantity": 1})],
         "content": None, "_usage": {}},
        text_reply("Paneer Tikka has been added."),
        {"tool_calls": [
            tc("add_to_cart", {"dish_id": "paneer-tikka", "quantity": -1}, "remove-old"),
            tc("add_to_cart", {"dish_id": "veg-biryani", "quantity": 1}, "add-new"),
        ], "content": None, "_usage": {}},
        text_reply("Done — I replaced Paneer Tikka with Vegetable Biryani."),
    ])

    first = run_turn(mcp, "Add Paneer Tikka")
    second = run_turn(mcp, "Actually, replace it with Vegetable Biryani", first["history"])

    assert mcp.cart == {"veg-biryani": 1}
    cart_mutations = [(args["dish_id"], args["quantity"])
                      for name, args in mcp.calls if name == "add_to_cart"]
    assert cart_mutations == [
        ("paneer-tikka", 1),
        ("paneer-tikka", -1),
        ("veg-biryani", 1),
    ]
    assert "replaced" in second["reply"].lower()


def test_conversation_can_increase_quantity_and_remove_a_dish(monkeypatch):
    mcp = FakeMCP()
    install_script(monkeypatch, [
        {"tool_calls": [tc("add_to_cart", {"dish_id": "paneer-tikka", "quantity": 1})],
         "content": None, "_usage": {}},
        text_reply("Added one Paneer Tikka."),
        {"tool_calls": [tc("add_to_cart", {"dish_id": "paneer-tikka", "quantity": 1})],
         "content": None, "_usage": {}},
        text_reply("Your Paneer Tikka quantity is now two."),
        {"tool_calls": [tc("add_to_cart", {"dish_id": "paneer-tikka", "quantity": -2})],
         "content": None, "_usage": {}},
        text_reply("Removed Paneer Tikka from your cart."),
    ])

    first = run_turn(mcp, "Add Paneer Tikka")
    second = run_turn(mcp, "Make it two", first["history"])
    assert mcp.cart == {"paneer-tikka": 2}
    third = run_turn(mcp, "Remove it from my cart", second["history"])

    assert mcp.cart == {}
    cart_mutations = [(args["dish_id"], args["quantity"])
                      for name, args in mcp.calls if name == "add_to_cart"]
    assert cart_mutations == [
        ("paneer-tikka", 1),
        ("paneer-tikka", 1),
        ("paneer-tikka", -2),
    ]
    assert "remove" in third["reply"].lower()


def test_follow_up_turn_receives_previous_constraints(monkeypatch):
    mcp = FakeMCP()
    observed = []
    install_script(monkeypatch, [
        {"tool_calls": [tc("search_restaurants", {
            "dish": "food", "veg_only": True, "max_price": 200
        })], "content": None, "_usage": {}},
        text_reply("I'll keep the options vegetarian and under ₹200."),
        {"tool_calls": [tc("search_restaurants", {
            "dish": "food", "veg_only": True, "max_price": 200, "min_spice": 3
        })], "content": None, "_usage": {}},
        text_reply("Here are spicy vegetarian options still under ₹200."),
    ], observed)

    first = run_turn(mcp, "Show vegetarian food under ₹200")
    second = run_turn(mcp, "Make it spicy", first["history"])

    assert len(observed) == 4  # each turn has a tool-call request and a final response
    second_context = json.dumps(observed[2], ensure_ascii=False)
    assert "Show vegetarian food under ₹200" in second_context
    assert "I'll keep the options vegetarian and under ₹200." in second_context
    searches = [args for name, args in mcp.calls if name == "search_restaurants"]
    assert searches[-1]["veg_only"] is True
    assert searches[-1]["max_price"] == 200
    assert searches[-1]["min_spice"] == 3


def test_vague_request_asks_for_clarification_without_tools():
    class NoTools:
        async def list_tools(self):
            raise AssertionError("A vague standalone request must clarify first")

    result = run_turn(NoTools(), "Something nice")

    assert "?" in result["reply"]
    assert result["pending"] is None
    assert result["trace"] == []
    assert result["cards"] == {}


def test_vague_request_clarifies_then_uses_the_user_answer(monkeypatch):
    mcp = FakeMCP()
    clarification = run_turn(mcp, "Something nice")
    assert "?" in clarification["reply"]
    assert mcp.calls == []

    install_script(monkeypatch, [
        {"tool_calls": [tc("search_restaurants", {
            "dish": "dessert", "max_price": 200
        })], "content": None, "_usage": {}},
        text_reply("Here are dessert options under ₹200."),
    ])
    follow_up = run_turn(
        mcp,
        "Something sweet under ₹200",
        clarification["history"],
    )
    assert any(name == "search_restaurants" for name, _ in mcp.calls)
    search = next(args for name, args in mcp.calls if name == "search_restaurants")
    assert search["max_price"] == 200
    assert "dessert" in search["dish"].lower()


def test_order_is_not_placed_until_explicit_confirmation(monkeypatch):
    mcp = FakeMCP()
    mcp.cart["paneer-tikka"] = 1
    install_script(monkeypatch, [
        {"tool_calls": [tc("preview_order", {})], "content": None, "_usage": {}},
        text_reply("No problem. I will not place the order yet."),
        {"tool_calls": [tc("preview_order", {})], "content": None, "_usage": {}},
    ])

    preview = run_turn(mcp, "I'd like to order this")
    assert preview["pending"]["id"] == "confirmation-1"
    assert not mcp.order_placed
    assert not any(name == "place_order" for name, _ in mcp.calls)

    not_ready = run_turn(mcp, "Not yet", preview["history"], preview["pending"])
    assert not mcp.order_placed
    assert not any(name == "place_order" for name, _ in mcp.calls)
    assert not_ready["pending"] is None

    refreshed = run_turn(mcp, "Show me the preview again", not_ready["history"])
    assert refreshed["pending"]["id"] == "confirmation-2"
    assert not mcp.order_placed

    # Only the explicit yes path may invoke place_order.
    confirmed = run_turn(mcp, "yes", refreshed["history"], refreshed["pending"])
    assert mcp.order_placed
    assert any(name == "place_order" for name, _ in mcp.calls)
    assert "placed" in confirmed["reply"].lower()
