# Permanent cloud deployment

This repository is prepared for a persistent Render deployment using the Blueprint in `render.yaml`:

- `twiggy-genie-web`: Next.js web service with an HTTPS API endpoint.
- `twiggy-genie-api`: FastAPI service, health checked at `/health`; Alembic upgrades run on startup.
- `twiggy-genie-db`: managed PostgreSQL with private-network-only access.

The web and API use paid always-on compute and the database uses a paid persistent plan. This avoids temporary tunnel URLs, laptop dependence, free-service sleep, and expiring free database storage. Review the current Render pricing and approve the monthly charges in your account before creating the Blueprint. The service names must be available in the Render workspace; if Render requires different names, update the matching API hostname in `render.yaml` and the CORS origin before deploying.

## Authorization required

There is no Git repository in this workspace, and neither GitHub nor a hosting CLI is authenticated here. To deploy:

1. Create a **private** GitHub repository and push this existing project (do not create a replacement application). Keep `.env`, `.env.local`, database files, and credentials out of Git.
2. Sign in to Render and authorize access to that private repository. Use Render's Blueprint deployment flow and select the repository's `render.yaml`.
3. Review and approve creation of the paid web services and managed database. Render will prompt for the environment variables marked `sync: false`.
4. Provide only Razorpay **Test Mode** values (`rzp_test_...` key ID, matching test key secret, and webhook secret) in Render's secret fields. Do not send them in chat or commit them. The backend rejects a non-test key ID. Leave all three blank/unconfigured if you want to test COD only.
5. Optionally add a Gemini API key in the backend service settings if Genie chat should use the hosted model.

Once created, the stable site URL is `https://twiggy-genie-web.onrender.com` (subject to service-name availability). A custom domain can be added later in Render and pointed to the provided DNS targets; it is not required for a stable public URL.

## Configuration and security

- Browser API requests use the same-origin frontend path and Next.js rewrites to the HTTPS backend. The frontend build also receives the backend URL for the configured rewrites.
- The backend's CORS allowlist is restricted to the frontend origin.
- Render generates `JWT_SECRET` and `ADMIN_API_TOKEN`; the managed database connection string is injected by Render and normalized to the installed psycopg v3 driver.
- The database is not publicly reachable. Schema migrations are applied by the backend container before serving traffic, and the dataset importer seeds/updates catalog data at startup.
- Never place `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, database credentials, admin tokens, or JWT secrets in `NEXT_PUBLIC_*` settings.
- Register the Razorpay webhook at `https://twiggy-genie-api.onrender.com/api/payments/webhook` in Razorpay **Test Mode** for `payment.captured` and `qr_code.credited`. Use the same webhook secret set in Render. If Render assigns a different API hostname, use that hostname instead.

## Post-deployment verification checklist

1. Confirm the site URL loads while this laptop is off and `/health` on the API responds with `{"status":"ok"}`.
2. Create a test account, add a dish to cart, and verify checkout shows the full review, address, subtotal, taxes, delivery, total, payment choices, and confirm action together.
3. Place a COD test order; verify its ID, tracking, order history, and cancellation.
4. With Razorpay Test Mode configured, run card, debit-card, UPI collect, and provider QR flows using Razorpay's sandbox payment tools. Verify each only creates an order after provider confirmation, then test tracking and cancellation/refund in Test Mode.
5. Confirm no card number, CVV, or OTP is submitted to or stored by Twiggy. The provider-hosted checkout owns card and UPI-ID entry.

Backend automated tests mock provider responses and cover the payment state transitions without making real transactions. They do not replace the live Test Mode checks above.
