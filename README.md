# Twiggy + Genie

An AI-assisted Indian food discovery and ordering application. The repository includes a Next.js/TypeScript/Tailwind web app, FastAPI + SQLAlchemy API, PostgreSQL deployment path, official Python MCP SDK Streamable HTTP endpoint, and Gemini-backed Genie agent.

> **Status note:** This is the implementation pass. Core catalog import, bearer auth, profile/dietary enforcement, cart, preview/confirmation, responsive UI, MCP tools, Genie, suggestions, group ordering, and order streaming are present. Hosted deployment and live third-party credentials remain external prerequisites.

## Dataset

`data/raw/` is the canonical source. The startup importer reads `restaurants.json` and `dishes.json`, preserves all source fields and stable IDs, and stores the original `spice_level=0` values (the README documents 1–5, but 430 records use 0). The CSV files are retained unchanged. `intents.json` has 40 actual evaluation scenarios. Dataset inspection found 120 restaurants, 3,000 dishes (25 per restaurant), and 40 intents; no duplicate IDs or orphan dishes. Five restaurant descriptions include prompt-injection-style text and are handled as untrusted catalog data.

## Local setup

Requirements: Python 3.11+, Node.js 22+, npm, and Docker Desktop (for PostgreSQL).

1. Copy `backend/.env.example` to `backend/.env`. Replace `JWT_SECRET`, `ADMIN_API_TOKEN`, and database credentials with generated secrets. Set `GEMINI_API_KEY` if Genie should call Gemini. **Never commit `.env` files or secrets.**
2. Start PostgreSQL and apps with `docker compose up --build` from the repository root. The database is seeded during the backend startup.
3. For local dev without Docker: in `backend`, create/select a virtual environment, install with `pip install -e '.[test]'`, then run `alembic upgrade head` and `python -m app.bootstrap`. Start the API with `uvicorn app.main:app --reload --port 8000`. In `frontend`, run `npm ci`, copy `.env.local.example` to `.env.local`, then `npm run dev`.
4. Open `http://localhost:3000`; API docs are at `http://localhost:8000/docs`.

The default local DB is SQLite (`backend/twiggy.db`) so the API and tests can be tried without Docker. Set `DATABASE_URL` to PostgreSQL for deployment. Migrations live in `backend/migrations/`.

## Evaluation bearer token

Request a fresh user for MCP/API testing:

```json
POST /api/eval/token
{
  "diet": "veg",
  "allergens": ["peanut"],
  "city": "Bengaluru",

Protected routes require Bearer auth. Main endpoints:


### Payments, order lifecycle, and delivery

Online payment uses Razorpay in test mode when configured. Copy the sandbox **Key ID**, **Key Secret**, and **Webhook Secret** into `backend/.env` as `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, and `RAZORPAY_WEBHOOK_SECRET`; never commit them. The Key ID is public and returned only to initialize the provider Checkout. The secret and webhook secret remain backend-only. Register `POST /api/payments/webhook` in the Razorpay dashboard for `payment.captured` and `qr_code.credited`, and use the exact webhook signing secret configured above. The backend verifies Checkout signatures and re-fetches/captures provider payments before confirming orders. Card number, expiry, CVV, and bank OTP/3-D Secure authentication are collected only by Razorpay Checkout; they are not sent to Twiggy or persisted.

Credit/debit card and hosted UPI payments use Razorpay Checkout. UPI QR is a provider-issued, single-use QR with a fixed amount; status is checked against the provider and QR callbacks are signature-verified. A payment must be captured with matching amount, currency, selected method, and provider order/QR reference before an online order is placed. Failed or cancelled provider Checkout flows do not create orders. If a capture succeeds but order validation fails, the backend initiates a refund and records refund-pending status. COD remains available without gateway credentials and is recorded as pending until an administrator records collection through `POST /api/admin/orders/{order_id}/payment/collect` with `X-Admin-Token`.

Order stages are `PLACED → ACCEPTED → PREPARING → FOOD_READY → OUT_FOR_DELIVERY → DELIVERED`; customer cancellation is available before completion, records a `CANCELLED` event, prevents subsequent status progression, and requests a gateway refund for paid online orders. Provider callbacks are idempotent per payment attempt/order. Run `alembic upgrade head` on existing databases before deploying the new schema. The frontend polls provider QR state and owned order state while the corresponding screens are open.
- `POST /api/auth/signup`, `POST /api/auth/login`
- `GET/PATCH /api/users/me`, `GET/POST /api/users/me/addresses`
- `GET /api/restaurants` with `city`, `cuisine`, `diet`, `max_price`, `min_rating`, `max_eta`, and `q` filters
- `GET /api/restaurants/{restaurant_id}/menu`
- `GET /api/cart`, `POST /api/cart/items`, `PATCH/DELETE /api/cart/items/{dish_id}`
- `POST /api/orders/preview`, `POST /api/orders`, `GET /api/orders`, `GET /api/orders/{order_id}`, `POST /api/orders/{order_id}/cancel`
- Admin-only `POST /api/admin/orders/{order_id}/advance` requires `X-Admin-Token` configured through `ADMIN_API_TOKEN`.

The preview generates a user-bound, single-use, 10-minute confirmation. Placement recalculates and checks the cart fingerprint, prices, safety, availability, restaurant status, and budget. Above ₹2,000, placement also requires `additional_approval: true`. ETA = maximum item preparation time + an estimate using restaurant-to-address haversine distance at 25 km/h + a 5-minute buffer.

## MCP client connection

Endpoint: `http://localhost:8000/mcp` (Streamable HTTP). Use an MCP client that supports Streamable HTTP and configure a Bearer token through that client's secure headers/secrets UI. Example connection metadata:

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "type": "http",
      "url": "http://localhost:8000/mcp",
      "headers": { "Authorization": "Bearer ${TWIGGY_TOKEN}" }
    }
  }
}
```

Replace the environment-variable syntax with the MCP client's supported secret interpolation; do not put a real token in committed config. The MCP server exposes exactly eight tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, and `cancel_order`. Each call resolves its user from the validated bearer JWT. Remote deployment must use HTTPS and explicitly configure the MCP SDK's transport security allowlist for the public hostname.

## Tests and evaluation

Run backend tests from `backend/` with `pytest`. Run the deterministic evaluation harness with `python scripts/evaluate_intents.py`; it consumes the real `data/raw/intents.json`, creates user profiles, exercises the real API/menu endpoints, and measures API calls and latency. It reports natural-language cases as untested unless Gemini is configured; a deterministic harness must not claim model success without actually making the calls. Gemini costs are reported as unknown when live provider usage metadata is unavailable.

### Evaluation results

**Local run, 2026-12-23:** 25 actual intent profiles were submitted to the local API; the harness inspected the real restaurant/menu records for each scenario. 14/25 were complete under the non-LLM checks (56%); the other 11 remain incomplete because their expected refusal, clarification, or injection-resistance behavior requires a live Genie/Gemini evaluation, and no `GEMINI_API_KEY` was configured. Recorded known-allergen violations in inspected safe menu results: 0. Mean API interactions: 22.24/intent (profile, search, menu inspections and applicable filter calls; not MCP tool-call count). Mean wall latency: 360.02 ms/intent. Gemini API cost: ₹0 / USD 0 for this run because no model calls were made; this is **not** a live model-cost estimate. Full per-intent output is in [backend/evaluation-results.json](backend/evaluation-results.json). The backend pytest suite passed 20 tests. These figures are local, deterministic-service measurements, not a 25-case Genie agent success claim.

## Deployment

For permanent hosting, see [DEPLOYMENT.md](DEPLOYMENT.md) and the Render Blueprint in `render.yaml`. The Blueprint provisions the frontend, API, and private managed PostgreSQL; deployment still requires connecting this existing source to an authenticated private GitHub repository and approving the hosting plan in the owner's Render account. Never commit `.env` files or provider credentials. Razorpay is restricted to Test Mode.

