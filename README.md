# Loomwell - clothing store with a multi-agent support desk

Two sides in one Streamlit app: **Storefront** (browse, bag, checkout, My orders, support chat) and **Admin console**
(dashboard, human approvals, add products, inventory, shipping updates, agent logs).

## Run it
```bash
pip install -r requirements.txt
cp .env1.example .env1      # then fill in OPENAI_API_KEY and ADMIN_PASSWORD
streamlit run cloth.py
```
With no `GOOGLE_SHEET_ID` it stores data in local CSV files under `data/`, so you can try everything immediately.
Sample products are seeded on first run. Test card ending `0002` is declined (good for the "payment failed" scenario).

## Google Sheets (all data)
1. Google Cloud Console -> create a project -> enable **Google Sheets API** and **Google Drive API**.
2. IAM -> Service accounts -> create one -> Keys -> JSON -> save as `service_account.json` next to `cloth.py`.
3. Create a blank Google Sheet, **share it (Editor) with the service account's email**, copy the ID from its URL into `GOOGLE_SHEET_ID`.
4. Start the app (`streamlit run cloth.py`): it creates the tabs Products, Orders, Payments, Shipments, Approvals, Tickets, Conversations, AgentLogs, Notifications.

## Gmail confirmations (Google Cloud Console)
1. Same project -> enable **Gmail API** -> OAuth consent screen (External, add your Gmail as a test user).
2. Credentials -> Create OAuth client ID -> **Desktop app** -> download as `credentials.json`.
3. Run `python gmail_auth.py` once and sign in; it writes `token.json`.
Emails go out for order confirmation, payment failure, support tickets, approval decisions and shipping updates.
Every attempt is recorded in the Notifications sheet.

## How the agents collaborate
Customer Support Agent -> Manager Agent -> Order / Inventory / Payment / Delivery agents (each with its own tools).
Cancellations and refunds never execute directly: they create a *Pending* row in Approvals, and the admin approves or rejects.
Approval refunds the payment, restocks items and emails the customer. Every tool call and delegation is logged to AgentLogs.

## Notes before going live
- The payment gateway in `payments.py` is a sandbox; replace `charge()` with Razorpay/Stripe.
- Sign-in is name + email only. Add OTP or password login so customers can't view each other's orders.
- Keep `.env1`, `service_account.json`, `credentials.json` and `token.json` out of git (see `.gitignore`).
# Loomwell - AI-powered clothing store with a multi-agent support desk

A full-stack e-commerce demo for a clothing brand. Customers shop, check out and get help from an AI support chat.
Behind the chat, **six collaborating agents** look up orders, payments, stock and deliveries. Sensitive actions
(cancellations and refunds) are **never automatic**: they wait for a human admin to approve. All data lives in
**Google Sheets**, and customers receive confirmations by **email through the Gmail API**.

> Built with Python, the OpenAI Agents SDK, Streamlit, Google Sheets API and Gmail API.

<!-- Add a demo GIF or screenshots here, e.g. ![Storefront](docs/storefront.png) -->

## Features

**Storefront (customers)**
- Product catalogue with search, category filters, sorting, sizes and a shopping bag
- Checkout with Card, UPI, Net Banking or Cash on Delivery (sandbox gateway)
- "My orders" with status, shipment tracking, approval status and *Retry payment*
- AI support chat: order status, failed payments, cancellations, stock alternatives, delivery delays

**Admin console**
- Dashboard: orders, paid revenue, pending approvals, low stock, support-ticket resolution status
- Human approval queue for cancellations and refunds (approve or reject with a note to the customer)
- Add and edit products, upload product photos, inventory view with low-stock alerts
- Update shipments (the customer is emailed automatically)
- Full agent execution logs, conversation history and email history

**Automation**
- Gmail API emails: order confirmed, payment failed, support request received, approval decision, shipping update
- Every record stored in Google Sheets tabs (see *Data model*)

## How the agents work

```mermaid
flowchart LR
    C[Customer] --> S[Customer Support Agent]
    S --> M[Manager Agent]
    M --> O[Order Management Agent]
    M --> I[Inventory Management Agent]
    M --> P[Payment Verification Agent]
    M --> D[Delivery Tracking Agent]
    O -- cancellation request --> H{{Human approval}}
    P -- refund request --> H
    H --> A[Admin console]
```

| Agent | Responsibility | Tools |
|---|---|---|
| Customer Support | Understands the request, delegates, writes the final reply, logs a ticket and emails the customer | `escalate_to_manager`, `log_ticket` |
| Manager | Coordinates specialists, merges findings, resolves conflicts | consults the four specialists |
| Order Management | Order lookup, status, address changes, cancellation requests | `get_order_details`, `list_my_orders`, `update_shipping_address`, `request_cancellation` |
| Inventory Management | Stock checks and alternatives | `check_stock`, `suggest_alternatives` |
| Payment Verification | Payment status, failed transactions, flags, refund requests | `verify_payment`, `request_refund` |
| Delivery Tracking | Carrier, status, ETA and delay detection | `track_shipment` |

Design notes:
- **Conflict resolution:** the payment transaction record outranks the order's payment label; the shipment record outranks the order status for delivery questions.
- **Human in the loop:** `request_cancellation` and `request_refund` only create a *Pending* row in `Approvals`. Approving it (admin) cancels the order, restocks items, marks the payment refunded and emails the customer.
- **Privacy:** every tool checks that the order belongs to the signed-in customer.
- **Auditability:** every delegation and tool call is written to the `AgentLogs` sheet.

## Project structure

```
cloth.py          entry point (Storefront + Admin navigation)
storefront.py     customer pages and support chat
admin.py          admin console
agents_app.py     the six agents and their tools
services.py       order, payment and approval business logic
db.py             Google Sheets / local CSV data layer (with retries and caching)
payments.py       sandbox payment gateway (replace for production)
notify.py         Gmail API email sender
media.py          product photo upload and resize
ui.py             styling and shared UI helpers
gmail_auth.py     one-time Gmail authorisation
check_sheets.py   Google Sheets connection check (optional helper)
```

## Quick start

```bash
git clone <your-repo-url>
cd loomwell
python -m venv .venv && .venv\Scripts\activate      # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env1.example .env1                                # Windows: copy .env1.example .env1
# edit .env1 (see below)
streamlit run cloth.py
```

With no `GOOGLE_SHEET_ID` the app stores data in local CSV files under `data/`, so you can try everything immediately.
Sample products are added on first run.

### Configuration (`.env1`)

| Variable | Purpose |
|---|---|
| `OPENAI_API_KEY` | Required for the support chat |
| `OPENAI_MODEL` | Default `gpt-4o-mini` |
| `ADMIN_PASSWORD` | Admin console password |
| `GOOGLE_SHEET_ID` | ID from the Google Sheet URL; leave empty for local CSV mode |
| `GOOGLE_SERVICE_ACCOUNT_FILE` | Default `loomwell_service_account.json` |
| `GMAIL_CREDENTIALS_FILE` / `GMAIL_TOKEN_FILE` | Default `loomwell_gmail_credentials.json` / `loomwell_gmail_token.json` |

### Google Sheets setup
1. In Google Cloud Console create a project and enable the **Google Sheets API** and **Google Drive API**.
2. Create a **service account**, add a JSON key, and save it as `loomwell_service_account.json`.
3. Create a blank Google Sheet and share it (**Editor**) with the service account's `client_email`.
4. Put the sheet ID in `GOOGLE_SHEET_ID`. The app creates all tabs on first run.

### Gmail setup
1. Enable the **Gmail API** in the same project and configure the OAuth consent screen (add yourself as a test user).
2. Create an **OAuth client ID (Desktop app)** and save it as `loomwell_gmail_credentials.json`.
3. Run `python gmail_auth.py` once and sign in. This creates `loomwell_gmail_token.json`.

### Try it
- Test card `4111 1111 1111 1111` succeeds; a card ending `0002` is declined (good for the failed-payment flow).
- Chat examples: *"Where is my order #10001?"*, *"I want to cancel my order."*, *"The product I ordered is unavailable. Can you suggest an alternative?"*
- Open **Admin console -> Approvals** to approve or reject the cancellation.

## Data model (Google Sheets tabs)
`Products`, `Orders`, `Payments`, `Shipments`, `Approvals`, `Tickets`, `Conversations`, `AgentLogs`, `Notifications`

## Security and production notes
- **Never commit secrets.** `.env1` and `loomwell_*.json` are in `.gitignore`. Rotate any key that has been shared.
- Customer sign-in is name + email only (demo). Add OTP or password login before real use.
- `payments.py` is a sandbox. Replace `charge()` with Razorpay, Stripe or PayU.
- Product photos are stored in `images/` on the machine running the app; use cloud storage when hosting.
- Gmail sending is limited by your Google account's daily quota.

## Roadmap
- Real payment gateway and webhooks
- Customer login with OTP
- Returns and exchanges agent
- Cloud image storage and a hosted deployment
- Automated tests and CI

## License
Add a license of your choice (for example MIT) before publishing.
