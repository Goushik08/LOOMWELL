import json, gspread, config

f = config.get("GOOGLE_SERVICE_ACCOUNT_FILE", "loomwell_service_account.json")
sid = config.get("GOOGLE_SHEET_ID")
print("Key file      :", f)
print("Sheet ID      :", repr(sid))
try:
    email = json.load(open(f))["client_email"]
    print("Share the sheet (Editor) with:", email)
    sh = gspread.service_account(filename=f).open_by_key(sid)
    print("SUCCESS - opened sheet:", sh.title)
except Exception as e:
    print("FAILED:", type(e).__name__, "-", e)
    if type(e).__name__ == "SpreadsheetNotFound":
        print("-> The Sheet ID is wrong, or the sheet is not shared with the email above.")
