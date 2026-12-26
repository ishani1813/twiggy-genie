# API and MCP Reference

Base URL: `https://twiggy-genie-6nzu.onrender.com`

All JSON endpoints use `Content-Type: application/json`. Unless marked **Public**, send
`Authorization: Bearer <token>`. A token is returned by signup, login, or the evaluation-token
endpoint. Tokens are user-scoped; a new login replaces the account's previous token.

## REST API

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/health` | Public | Deployment health check; returns `{"status":"ok"}`. |
| POST | `/api/signup` | Public | Create a real account and return a bearer token. |
| POST | `/api/login` | Public | Verify credentials and return a new bearer token. |
| POST | `/api/eval/token` | Public | Create an isolated evaluation user and return a token. |
| GET | `/api/me` | Required | Return the current user's diet, allergens, city and budget. |
| PUT | `/api/profile` | Required | Update profile and delivery address. |
| GET | `/api/address` | Required | Read the saved delivery address. |
| PUT | `/api/address` | Required | Save the delivery address. |
| GET | `/api/restaurants` | Required | Search restaurants and matching dishes. |
| GET | `/api/restaurants/{restaurant_id}/menu` | Required | Read a restaurant's safe menu. |
| GET | `/api/cart` | Required | Read the current user's cart. |
| POST | `/api/cart` | Required | Add a dish or adjust its quantity. |
| PUT | `/api/cart/{dish_id}` | Required | Set absolute quantity (0–20; zero removes). |
| DELETE | `/api/cart/{dish_id}` | Required | Remove a cart item. |
| POST | `/api/orders/preview` | Required | Preview cart and create a short-lived confirmation. |
| POST | `/api/orders` | Required | Place an order using a valid confirmation. |
| GET | `/api/orders` | Required | List the current user's orders. |
| GET | `/api/orders/{order_id}` | Required | Track one owned order. |
| POST | `/api/orders/{order_id}/cancel` | Required | Cancel an order still in PLACED or ACCEPTED state. |
| POST | `/api/chat` | Required | Send a message to Genie; returns reply, history, pending confirmation, tool trace and cart. |

### Request bodies and query parameters

**Signup** `POST /api/signup`:
```json
{
  "email": "demo@example.com",
  "password": "at-least-8-characters",
  "diet": "veg",
  "allergens": ["peanut"],
  "city": "Bengaluru",
  "budget": 500,
  "address": "Example delivery address, Bengaluru"
}
```
Supported diets: `veg`, `jain`, `eggetarian`, `nonveg`. Email must be valid;
password length is 8–100; address length is 5–200 characters.

**Login** `POST /api/login`: `{"email":"demo@example.com","password":"..."}`.

**Evaluation token** `POST /api/eval/token`: `{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}`.
This creates a new user; use it for tests, not as a permanent account.

**Profile update** `PUT /api/profile`: same profile fields as signup, including `address`.
**Address update** `PUT /api/address`: `{"address":"New delivery address"}`.

**Restaurant search** `GET /api/restaurants` query parameters:

| Parameter | Type | Default | Meaning |
|---|---|---:|---|
| `cuisine` | string | none | Exact case-insensitive cuisine match. |
| `veg_only` | boolean | false | Further restrict results to vegetarian dishes. |
| `max_price` | number | none | Maximum matching dish price. |
| `min_rating` | number | 0 | Minimum restaurant rating. |
| `max_eta` | integer | none | Maximum estimated dish ETA in minutes. |
| `dish` | string | none | Dish name or supported category such as chaat, crunchy or dessert. |
| `min_spice` | integer | 0 | Minimum spice level. |
| `limit` | integer | 10 | Result limit, clamped to 1–50. |

**Add to cart** `POST /api/cart`: `{"dish_id":"<catalog-dish-id>","quantity":1}`.
Quantity is a delta; negative values reduce quantity and may remove the item.
**Set quantity** `PUT /api/cart/{dish_id}`: `{"quantity":2}` (absolute 0–20).

**Place order** `POST /api/orders`:
```json
{"confirmation_id":"<id-returned-by-preview>","confirm_large":false}
```
The confirmation expires after five minutes, belongs to one user and one cart snapshot, and
can be used once. Orders above ₹2,000 require `confirm_large: true` after a second explicit
confirmation. A saved delivery address is required.

**Chat** `POST /api/chat`:
```json
{"message":"Find vegetarian food under 300","history":[],"pending":null}
```
The response contains `reply`, sanitized `history`, `pending`, `trace`, token usage,
display `cards`, and the latest `cart`.

### Response and error conventions

Successful responses are JSON. Authentication failures return HTTP 401; unknown cities
return HTTP 422; duplicate signup email returns HTTP 409; invalid business operations raised
as `ValueError` return HTTP 400. Request-schema validation uses FastAPI's HTTP 422 response.
Not-found restaurant menu requests return HTTP 404. Model-provider failures from Genie return
HTTP 502. Exact error details are returned in the JSON `detail` field (or `error` in tool
results).

## MCP server

- Endpoint: `POST https://twiggy-genie-6nzu.onrender.com/mcp`
- Transport: MCP Streamable HTTP (JSON response mode).
- Authentication: `Authorization: Bearer <token>` on the MCP request.
- Protocol discovery: use an MCP-compatible client / Inspector and list tools after connecting.
- All eight tools resolve the bearer token to a user and use the same catalog, safety, cart
  and order functions as the REST API. The MCP server rejects missing/invalid bearer tokens.

### Tool contracts

All parameters below are typed MCP tool arguments. Fields described as optional have defaults.

| Tool | Input | Output |
|---|---|---|
| `search_restaurants` | `cuisine?: string`, `veg_only?: boolean=false`, `max_price?: number`, `min_rating?: number=0`, `max_eta?: integer`, `dish?: string`, `min_spice?: integer=0` | Array of restaurants: `id`, `name`, `cuisine`, `rating`, `eta_minutes`, `lat`, `lng`, and `matches[]` (dish `id`, `name`, `price`, `spice_level`, `allergens`, `eta_minutes`, `veg_type`). |
| `get_menu` | `restaurant_id: string` | `id`, `restaurant`, `cuisine`, `rating`, `open`, location and `dishes[]` with id, name, price, spice, allergens, veg type and ETA. |
| `add_to_cart` | `dish_id: string`, `quantity?: integer=1` (delta; negative reduces) | Cart: `restaurant_id`, `items[]` (dish_id, name, quantity, price), `total`, `eta_minutes`, `over_budget`. |
| `view_cart` | No arguments | Same Cart object. |
| `preview_order` | No arguments | Cart plus `confirmation_id` and `needs_large_order_confirmation`. |
| `place_order` | `confirmation_id: string`, `confirm_large?: boolean=false` | Order status: `order_id`, `status`, `items[]`, `total`, `eta_minutes`. |
| `track_order` | `order_id: integer` | Order status object for an order owned by the authenticated user. |
| `cancel_order` | `order_id: integer` | Updated order status; cancellation is allowed only before PREPARING. |

### Safe ordering sequence

1. Call `add_to_cart` for the selected dish.
2. Call `preview_order`; show the returned items and total to the user.
3. Wait for explicit user confirmation.
4. Call `place_order` with the returned `confirmation_id`. Above ₹2,000, obtain a second
   explicit confirmation and set `confirm_large=true`.

A confirmation is invalidated by expiry, reuse, another user's token, or a changed cart.
Genie's own agent does not expose `place_order` to the model; its server-side confirmation
handler performs placement only after an explicit yes.

For interactive OpenAPI details, see `/docs` on the deployed service.
