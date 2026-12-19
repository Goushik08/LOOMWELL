"""Run once:  python gmail_auth.py
Opens a browser so you can authorise the Gmail API; saves token.json."""
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/gmail.send"]
flow = InstalledAppFlow.from_client_secrets_file("credentials.json", SCOPES)
creds = flow.run_local_server(port=0)
open("token.json", "w").write(creds.to_json())
print("Saved token.json - Gmail confirmations are now enabled.")
