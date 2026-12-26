# Twiggy Genie — Final Demo Walkthrough

This is a recording and judging walkthrough, not a claim that every optional feature exists.
Use a fresh test account and keep the live app, GitHub Actions results, and MCP Inspector ready
before recording.

## Before recording

- Open the live app: https://twiggy-genie-6nzu.onrender.com
- Open the repository: https://github.com/ishani1813/twiggy-genie
- Keep the latest passing CI run ready:
  https://github.com/ishani1813/twiggy-genie/actions/runs/51924762566
- Keep the 40/40 live evaluation ready:
  https://github.com/ishani1813/twiggy-genie/actions/runs/51922679711
- If demonstrating MCP externally, start MCP Inspector and use Streamable HTTP,
  `https://twiggy-genie-6nzu.onrender.com/mcp`, and a newly generated bearer token.
- Use a test account, not a personal account. Do not show passwords, API keys, bearer tokens,
  environment variables, or private deployment settings on screen.
- Wake the Render service before the recording. Its free tier may cold-start.
- Keep the demo order small and cancel it immediately if demonstrating cancellation.
  Checkout is simulated; no payment is collected.

## Suggested 20-minute walkthrough

| Time | Segment | What to show and explain |
|---|---|---|
| 0:00–1:00 | Introduction | Twiggy Genie is a food-ordering app with a commerce API, a remote authenticated MCP server, and a web agent that uses the same MCP tools. |
| 1:00–3:00 | Architecture | Show `ARCHITECTURE.md`. Explain FastAPI, SQLAlchemy/Postgres, catalog and order services, shared safety rules, LLM tool-calling, and the Streamable HTTP MCP endpoint. |
| 3:00–5:00 | Account and preferences | Create or log in to a test account. Point out city, diet, allergen and budget profile fields. Explain that the bearer token maps requests to one user and only its hash is stored. |
| 5:00–8:00 | Genie discovery | Ask: `I'm vegetarian and allergic to peanuts. Find spicy food under ₹300 that can arrive within 30 minutes.` Show the tool trace and returned restaurant/dish cards. Explain that the constraints are applied by the catalog and safety code, not only by the model prompt. |
| 8:00–10:00 | Explore and menu | Open **Explore your city**, select a restaurant, and open its full menu. Add one dish. Explain that the same catalog and menu functions serve the UI, agent and MCP clients. |
| 10:00–13:00 | Cart and address | Add a second dish if useful. Use plus/minus to change quantity and Remove to delete an item. Change and save the delivery address. Show the updated total. |
| 13:00–15:00 | Confirmation and order | Use checkout or ask Genie to order. Show the preview with exact items, quantity, total and address. Confirm explicitly. Explain that a preview creates a short-lived, user-bound confirmation tied to a cart fingerprint; orders above ₹2,000 require another confirmation. |
| 15:00–16:30 | Order history | Open **My orders**. Show the restaurant, items, total and ETA. Use **Track status**. If still eligible, demonstrate **Cancel order** and show the cancelled state. |
| 16:30–18:30 | MCP client | In MCP Inspector, connect with Streamable HTTP and bearer authorization. List the eight tools. Demonstrate search, menu, cart, preview, then track/cancel on an isolated test order if time permits. Do not expose the token in the recording. |
| 18:30–20:00 | Evidence and close | Show passing CI, the 40/40 sample evaluation artifact, and the README. State clearly that these are public sample results; the 15 hidden ordering tests are evaluated separately. Mention known trade-offs: no real payment, city-level ETA approximation, and free-tier cold starts. |

## Reliable prompts for the live demo

Use one at a time and wait for Genie to finish:

1. `I'm vegetarian and allergic to peanuts. Find spicy options under ₹300, arriving within 30 minutes.`
2. `Show me the full menu for [restaurant shown in the results].`
3. `Add [one exact dish shown in the menu] to my cart.`
4. `Add one more of that.`
5. `Show my cart and total.`
6. `I want to order this. Show me the final order before placing it.`
7. After reviewing the preview: `Yes, place the order.`

If Genie cannot find the exact named dish, do not pretend it did. Explain that the exact dish was unavailable and choose an item visibly present in the menu.

## Final manual regression checklist

Do this once in the deployed UI before recording:

- [ ] Landing page and header login/create-account buttons open the correct form.
- [ ] Sign-up and login work; account preferences are correct.
- [ ] Explore loads restaurants for the selected city and full menus open.
- [ ] Chat search respects city, diet, allergens, budget, dish and ETA constraints.
- [ ] Cart add, plus, minus, remove and total all work.
- [ ] Delivery address can be changed and saved.
- [ ] Preview shows the right items, quantities, total and address.
- [ ] Order appears in My Orders with the right restaurant and dish names.
- [ ] Track status refreshes the order.
- [ ] Cancellation works only before preparation; after preparation it should be refused.
- [ ] New chat and My Orders navigation work without unexpectedly clearing the current conversation.
- [ ] Log out and log back in work.

## Honest limitations to disclose if asked

- The 40/40 result covers the supplied sample intents only; it does not prove the 15 hidden ordering tests pass.
- Order status is simulated from elapsed time; there is no restaurant integration, payment gateway, or live delivery partner.
- Delivery addresses are stored as text, not geocoded. ETA is an approximation based on straight-line distance.
- Genie is not token-streamed and may take several seconds per turn; the free deployment may need to wake up after inactivity.
- Preference memory from previous orders and live tracking push notifications are not implemented.
