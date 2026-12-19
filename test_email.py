import os, config
tok = config.get("GMAIL_TOKEN_FILE", "loomwell_gmail_token.json")
print("Token file:", tok, "| exists:", os.path.exists(tok))
print("Old token.json exists:", os.path.exists("token.json"))
import notify
to = input("Send test email to: ")
print("Result:", notify.send(to, "Loomwell test", "Test email", "<p>It works.</p>"))
