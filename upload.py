"""The YouTube sign-in, kept for READING the channel (analytics, comments, channel sync). The studio no longer uploads or changes anything on YouTube
(29 Dec 2026, the owner's order): finished videos go to the owner's own publishing platform through handoff.py."""
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

import config

SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly"]  # same as dashboard.py
SECRET = config.ROOT / "client_secret.json"
TOKEN = config.ROOT / "token.json"


def load_creds(path: Path | None = None):
    """The saved login with the permissions it was granted. Never pass a scope list here: Credentials would keep that list and save it back on the next
    refresh, which silently dropped the edit and analytics permissions an hour after each reconnect."""
    return Credentials.from_authorized_user_file(str(path or TOKEN))


def save_token(creds, path: Path | None = None) -> None:
    """Save the login: renamed into place with owner-only permissions (anyone who copies it can upload to the channel). 23 Nov 2026: every refresh
    (hourly, and in every process whose access token had run out) rewrote token.json in place; a cut in that moment left half a login and the owner
    had to reconnect in a browser. Two processes refreshing at once now each write a whole file; the last one stays."""
    import checkpoint

    checkpoint.write_text_atomic(path or TOKEN, creds.to_json(), mode=0o600)


def _service():
    creds = load_creds() if TOKEN.exists() else None
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not SECRET.exists():
                raise SystemExit("client_secret.json missing. Follow the YouTube setup steps in README.md.")
            creds = InstalledAppFlow.from_client_secrets_file(str(SECRET), SCOPES).run_local_server(port=0)
        save_token(creds)
    return build("youtube", "v3", credentials=creds)
