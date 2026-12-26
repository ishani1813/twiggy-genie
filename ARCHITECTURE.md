# Architecture

One FastAPI service on Render, one Postgres database on Neon, one LLM provider.

```
 Claude Desktop / Cursor / Inspector            Browser (Genie page)
              |                                         |
              | MCP, Streamable HTTP                    | POST /api/chat
              | Authorization: Bearer <token>           | Authorization: Bearer <token>
              v                                         v
      +----------------+                       +----------------+
      |  /mcp          |  <---- MCP client ----|  agent.py      |---- LLM API
      |  mcp_server.py |       (same tools)    |  (Genie)       |     (tool calling)
      +-------+--------+                       +----------------+
              |  token -> user, then calls
              v
      +----------------+        +--------------+
      | catalog.py     |------->|  safety.py   |  diet, allergens, closed restaurants
      | orders.py      |        +--------------+
      +-------+--------+
              v
          Postgres (SQLAlchemy)
```

The REST routes (`/api/restaurants`, `/api/cart`, `/api/orders`, ...) call the same
functions as the MCP tools. Genie talks to my own `/mcp` endpoint as an MCP client with the
user's token, so Genie and an outside assistant use exactly the same tools and rules.

## Data model

| Table | Purpose |
|---|---|
| `restaurants`, `dishes` | Seeded from the dataset with the original ids |
| `users` | Profile (diet, allergens, city, location, budget), email and Argon2 password hash for real accounts, and a SHA-256 hash of the current token |
| `addresses` | Delivery address text per user |
| `cart_items` | One row per user and dish; every query is filtered by the caller's user id |
| `confirmations` | One row per preview: id, user, fingerprint of the cart, expiry, used flag |
| `orders` | Items, total, creation time, ETA, cancelled flag |

Tokens are random 32-byte strings. Only their hash is stored, so a database leak does not
give out usable tokens.

## Safety rules live in code (`safety.py`)

- `is_safe(dish, diet, allergens)` decides whether a dish may be shown or added.
- Search and menus filter out dishes that fail diet or allergen rules.
- `add_to_cart` checks diet, allergens, city and open status again. Cart views and order
  previews re-check the items already in the cart, so a profile change or stale cart cannot
  slip an unsafe dish through.
- Search excludes closed restaurants. `get_menu` can still display a same-city restaurant
  marked closed (the response includes its `open` flag), but adding dishes from it is refused.
  Restaurants in another city are not accessible through `get_menu` or ordering.
- The model is told the rules, but nothing depends on it following them.

Restaurant `description` text is never returned by any endpoint or tool. The dataset has
prompt injections in it, and the safest defence is that the model never reads that field.
Other tool results are still marked as data in the system prompt.

## Why the confirmation id lives in code

`preview_order` stores a row with a random id, the user, a hash of the cart items and
prices, and a 5-minute expiry. `place_order` then:

1. rejects an unknown, expired, used or other-user's id;
2. rebuilds the cart and rejects the order if its hash differs, so editing the cart after
   the preview needs a new preview;
3. asks again if the total is above ₹2,000;
4. marks the id used with one conditional `UPDATE ... WHERE used = false` and continues only
   if exactly one row changed, so two simultaneous requests cannot both succeed.

A prompt saying "always confirm first" can be talked out of it. This cannot.

## How Genie decides

`agent.py` runs a loop of at most 8 model calls per user message, with the MCP tool schemas
passed as the model's tools.

- **Ask or act:** the system prompt tells it to ask exactly one short question when a
  request is too vague to choose a dish, and otherwise to search and act.
- **Ordering:** the model is **not given `place_order`**. When it calls `preview_order`,
  Python shows the cart itself and stores the pending confirmation. Only when the next user
  message is an explicit yes does Python call `place_order`. Above ₹2,000 it asks for a
  second yes first. Any other message clears the pending confirmation.
- **Editing:** `add_to_cart` adds to the quantity and accepts negative numbers, which is how
  "make it two" and "swap it for something less spicy" work. The browser's direct quantity
  endpoint instead accepts an absolute quantity from 0 to 20, with 0 removing the item.
- **State:** the server keeps no chat state. The browser sends the history back each turn.
  A user can only change their own history, and the server checks every action anyway.

## Order lifecycle

Status is calculated from the time since placement: `PLACED` (first minute), `ACCEPTED`
(until 3 minutes), `PREPARING`, `OUT_FOR_DELIVERY` (from 60% of the ETA), `DELIVERED` (at the
ETA). Nothing runs in the background, so it survives the free server sleeping. Cancelling is
allowed only in the first two states.

## Trade-offs

- A single service is simpler to deploy and debug than three, but the agent's own HTTP calls
  to `/mcp` add some latency.
- Straight-line ETAs and city-level locations are crude but predictable.
- Calculated status avoids a worker but cannot push live updates.
- Resending the chat history keeps the server stateless but grows each request.

## What I would do next

Streaming replies, push notifications for order status, cached menus to cut latency,
preference memory from past orders, rate limiting on the token and login routes, and many
more unit tests for the cart and order rules.
