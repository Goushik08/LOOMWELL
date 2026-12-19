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
