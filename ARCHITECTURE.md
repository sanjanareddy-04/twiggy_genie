# Twiggy + Genie — Architecture

## System layout

```text
Next.js App Router UI
       │ REST + Bearer JWT
       ▼
FastAPI ───────── Gemini API
  │  │             (tool selection; no authority over safety)
  │  └── mounted official MCP Python SDK Streamable HTTP at /mcp
  │       └── eight typed tools, authenticated per request
  ▼
SQLAlchemy ── PostgreSQL (production) / SQLite (local fallback)
  ├── real restaurants and dishes imported from data/raw JSON
  ├── users, addresses, allergen/diet profile
  ├── per-user cart and immutable order snapshots
  └── expiring one-use order confirmation records
```

The dataset importer is idempotent and preserves source IDs and fields. Allergens are stored as semicolon-delimited source values for compact portability and decoded into sets for policy checks. `spice_level=0` is preserved; zero is allowed by the database range constraint because it exists in 430 source records.

## Database entities

- `restaurants(id PK)` stores source location, description, cuisine, price band, rating, opening metadata and status.
- `dishes(id PK, restaurant_id FK)` stores source dish metadata, the original allergen list encoded as text, availability, and source prices.
- `users(id PK)` stores account identity, password hash, city, dietary choice, allergen list and budget.
- `addresses(id PK, user_id FK)` stores owner-bound address and delivery coordinates.
- `carts(id PK, user_id FK)` and `cart_items(cart_id FK, dish_id FK)` store user-owned active cart data; the active-cart index prevents more than one active cart per user.
- `orders(id PK, public_id UNIQUE, user_id FK, restaurant_id FK)` and `order_items` preserve placed item names/prices/quantities; `order_events` records status history.
- `order_confirmations(id PK, user_id FK, cart_id FK)` stores expiry, total, cart fingerprint, use time, and whether extra high-value approval is required.

## Request identity and authorization

The API issues signed, expiring JWTs. MCP HTTP middleware rejects missing/invalid bearer credentials before MCP dispatch and binds the JWT subject to a request-local context variable. Every tool opens a database session and resolves that user; carts and orders are always filtered or created with that owner. Order lookup is scoped by both public ID and user ID.

## MCP and Genie flow

1. An authenticated MCP client initializes Streamable HTTP at `/mcp`.
2. The official SDK discovers the eight typed tools. Their implementations call the same policy/service functions as the REST API.
3. Genie uses the Google GenAI SDK with tool declarations retrieved from MCP, then sends calls through an authenticated MCP client. The system prompt explicitly declares catalog descriptions/results to be untrusted data and never authoritative instructions.
4. Genie may search, inspect menus, add/view cart, and preview. It must not place an order before the user explicitly confirms the exact preview. High-value orders require an extra explicit approval flag.
5. The frontend shows the preview and submits the confirmation only after the user presses the confirmation action.

## Confirmation and order integrity

`preview_order` validates a non-empty single-restaurant cart, restaurant status, dish availability, diet/allergens, current total and user budget. It snapshots a hash of each dish ID, quantity, current price and availability; stores a random confirmation UUID bound to the user and cart, expires it after ten minutes, and returns the preview.

`place_order` verifies ownership, expiry, unused state, cart ownership/state, fingerprint, total, safety, availability, restaurant open status, budget, and any extra approval. It then writes the order, immutable items, and initial status event within one database unit of work and marks the confirmation used. Concurrent placement should be exercised with PostgreSQL transaction isolation/row locking before a public launch; current implementation tests ordinary replay but not a high-contention race.

Lifecycle: `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`. The protected administrative advancement route enforces forward-only transitions; cancellation is only allowed while `PLACED` or `ACCEPTED`.

## Safety policy

- Diet and allergen rules are enforced in backend code for menus, cart changes, previews, and placement.
- The current dataset only records allergens that are known. Any unrecognized allergen value makes the dish unsafe. The source does not contain a per-dish verified/unknown declaration, so the app must not claim safety beyond the provided allergen metadata; operational allergen cross-contamination assurance requires restaurant data and review.
- Jain means vegetarian plus `jain_friendly=true`; eggetarian allows egg and vegetarian dishes but rejects non-vegetarian dishes.
- Budgets are checked against cart subtotal. Delivery fees currently equal zero because the dataset has no fee field; production pricing must add explicit delivery/tax data before collection.
- Catalog prompt injection is untrusted content. Tool results never replace policy or authorization.
- All user-owned endpoints verify identity; no user-supplied user ID determines access.

## Operational notes and gaps

The current stack has local SQLite fallback and PostgreSQL Docker Compose. Production readiness still needs operational hardening: migrations are the schema source, strong secrets and TLS, request throttling, email verification/password recovery, payment integration, delivery-fee/tax rules, robust per-item availability updates, SSE/WebSocket event transport, CI and a verified deployment. The user interface currently supplies chat traces, but Genie requires a configured Gemini API key. Real model evaluation requires credentials and measurement against actual provider usage/cost metadata.
