
import base64
from pathlib import Path
from email.mime.text import MIMEText
from email.utils import parseaddr

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build


ROOT = Path(__file__).resolve().parents[1]
TOKEN_FILE = ROOT / "data" / "gmail_token.json"

SCOPES = [
    "https://www.googleapis.com/auth/gmail.send"
]


def get_gmail_service():
    if not TOKEN_FILE.exists():
        raise FileNotFoundError(
            "Gmail token not found. Run python -m app.gmail_auth first."
        )

    credentials = Credentials.from_authorized_user_file(
        str(TOKEN_FILE),
        SCOPES,
    )

    if credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())

        TOKEN_FILE.write_text(
            credentials.to_json(),
            encoding="utf-8",
        )

    if not credentials.valid:
        raise RuntimeError(
            "Gmail authorization is invalid. Reauthenticate."
        )

    return build(
        "gmail",
        "v1",
        credentials=credentials,
        cache_discovery=False,
    )


def send_email(recipient, subject, body):
    recipient = recipient.strip()
    parsed_name, parsed_email = parseaddr(recipient)

    if not parsed_email or "@" not in parsed_email:
        raise ValueError("A valid recipient email is required.")

    if not subject.strip():
        raise ValueError("Email subject cannot be empty.")

    if not body.strip():
        raise ValueError("Email body cannot be empty.")

    message = MIMEText(body, "plain", "utf-8")
    message["to"] = parsed_email
    message["subject"] = subject

    encoded_message = base64.urlsafe_b64encode(
        message.as_bytes()
    ).decode()

    service = get_gmail_service()

    result = service.users().messages().send(
        userId="me",
        body={"raw": encoded_message},
    ).execute()

    return {
        "message_id": result.get("id"),
        "thread_id": result.get("threadId"),
        "recipient": parsed_email,
    }
