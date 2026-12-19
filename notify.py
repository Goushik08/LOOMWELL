"""Customer emails through the Gmail API (Google Cloud Console OAuth).
Every attempt is also written to the Notifications sheet."""
import base64, os
from email.message import EmailMessage
import config, db

SCOPES = ["https://www.googleapis.com/auth/gmail.send"]


def _service():
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build
    if not os.path.exists("loomwell_gmail_token.json"):
        return None
    creds = Credentials.from_authorized_user_file("loomwell_gmail_token.json", SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        open("loomwell_gmail_token.json", "w").write(creds.to_json())
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def _wrap(title: str, body: str) -> str:
    return f"""<div style="font-family:Arial,sans-serif;max-width:560px;margin:auto;border:1px solid #e5e7eb;border-radius:12px;overflow:hidden">
<div style="background:#0F172A;color:#fff;padding:18px 24px;font-size:20px;font-weight:700">{config.BRAND}</div>
<div style="padding:24px;color:#0F172A;line-height:1.55"><h2 style="margin-top:0">{title}</h2>{body}</div>
<div style="background:#F0F1F4;padding:12px 24px;font-size:12px;color:#64748b">Reply to this email or use the support chat in your Loomwell account.</div></div>"""


def send(to: str, subject: str, title: str, body_html: str):
    status = "Skipped (Gmail not configured)"
    try:
        svc = _service()
        if svc:
            m = EmailMessage()
            m["To"], m["Subject"] = to, subject
            m.set_content(title)
            m.add_alternative(_wrap(title, body_html), subtype="html")
            raw = base64.urlsafe_b64encode(m.as_bytes()).decode()
            svc.users().messages().send(userId="me", body={"raw": raw}).execute()
            status = "Sent"
    except Exception as e:
        status = f"Failed: {str(e)[:120]}"
    db.insert("Notifications", ts=db.now(), to=to, subject=subject, status=status)
    return status
