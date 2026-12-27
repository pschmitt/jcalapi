"""What the settings page shows. Secrets are only reported as set or not."""

import json
import os

REFRESH_MINUTES = 5

# (variable, label, required, secret, default)
BACKENDS = {
    "google": {
        "title": "Google Calendar",
        "options": [
            ("GOOGLE_CREDENTIALS", "Credentials file", True, False, None),
            ("GOOGLE_CLIENT_FILE", "Sign-in client file", False, False, None),
            ("GOOGLE_TOKEN_FILE", "Saved sign-in file", False, False, None),
            ("GOOGLE_REDIRECT_URL", "Sign-in address", False, False, None),
            ("GOOGLE_CALENDAR_REGEX", "Calendar filter", False, False, None),
        ],
    },
    "exchange": {
        "title": "Exchange",
        "options": [
            ("EXCHANGE_USERNAME", "Username", True, False, None),
            ("EXCHANGE_PASSWORD", "Password", True, True, None),
            ("EXCHANGE_EMAIL", "Email address", False, False, None),
            ("EXCHANGE_SHARED_INBOXES", "Shared inboxes", False, False, None),
            ("EXCHANGE_AUTODISCOVERY", "Autodiscovery", False, False, "true"),
            ("EXCHANGE_SERVICE_ENDPOINT", "Server", False, False, None),
            ("EXCHANGE_AUTH_TYPE", "Authentication", False, False, None),
            ("EXCHANGE_VERSION", "Version", False, False, None),
        ],
    },
    "confluence": {
        "title": "Confluence",
        "options": [
            ("CONFLUENCE_URL", "Address", True, False, None),
            ("CONFLUENCE_USERNAME", "Username", True, False, None),
            ("CONFLUENCE_PASSWORD", "Password", True, True, None),
            (
                "CONFLUENCE_CONVERT_EMAIL",
                "Convert email addresses",
                False,
                False,
                "false",
            ),
        ],
    },
}

GENERAL = [
    ("HOST", "Listens on", False, False, "127.0.0.1"),
    ("PORT", "Port", False, False, "7042"),
    ("JCALAPI_SECRET", "Password", False, True, None),
    ("WORKERS", "Worker processes", False, False, "2"),
    ("PAST_DAYS_IMPORT", "Past days to load", False, False, "0"),
    ("FUTURE_DAYS_IMPORT", "Future days to load", False, False, "14"),
    ("LOG_LEVEL", "Log level", False, False, "INFO"),
]


def _option(name, label, required, secret, default):
    value = os.environ.get(name) or None
    return {
        "name": name,
        "label": label,
        "required": required,
        "secret": secret,
        "set": value is not None,
        "value": None if secret else (value or default),
    }


def _google_login():
    """Which kind of login GOOGLE_CREDENTIALS holds."""
    try:
        with open(os.environ["GOOGLE_CREDENTIALS"], encoding="utf-8") as f:
            info = json.load(f)
    except (KeyError, OSError, ValueError):
        return "unreadable"
    return (
        "stored_login"
        if info.get("type") == "authorized_user"
        else "oauth_client"
    )


def describe():
    backends = []
    for key, backend in BACKENDS.items():
        options = [_option(*x) for x in backend["options"]]
        missing = [
            x["name"] for x in options if x["required"] and not x["set"]
        ]
        res = {
            "id": key,
            "title": backend["title"],
            "enabled": not missing,
            "missing": missing,
            "options": options,
        }
        if key == "google" and not missing:
            res["login"] = _google_login()
        backends.append(res)
    return {
        "refresh_minutes": REFRESH_MINUTES,
        "general": [_option(*x) for x in GENERAL],
        "backends": backends,
    }
