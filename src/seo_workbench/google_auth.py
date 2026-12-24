"""Access tokens for Google APIs from a service-account key file.

The key path comes only from the environment variable SEO_GSC_KEY. The key is read, used to
sign one JWT, and never copied, logged or printed. Without it every Google call fails closed.
"""

from __future__ import annotations

import json
import os
import time

import jwt
import requests

from .errors import WorkbenchError

KEY_ENV = "SEO_GSC_KEY"
GSC_SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"
TOKEN_LIFETIME_SECONDS = 3600
JWT_GRANT = "urn:ietf:params:oauth:grant-type:jwt-bearer"


def load_service_account() -> dict:
    path = os.environ.get(KEY_ENV)
    if not path:
        raise WorkbenchError(f"set {KEY_ENV} to the path of a service-account JSON key")
    try:
        with open(path, encoding="utf-8") as handle:
            key = json.load(handle)
    except OSError:
        raise WorkbenchError(f"{KEY_ENV} points to a file that cannot be read") from None
    except json.JSONDecodeError:
        raise WorkbenchError(f"{KEY_ENV} points to a file that is not JSON") from None
    missing = [f for f in ("client_email", "private_key", "token_uri") if f not in key]
    if missing:
        raise WorkbenchError(f"service-account key lacks {', '.join(missing)}")
    return key


def access_token(scope: str = GSC_SCOPE, http=requests) -> str:
    """Exchange a signed JWT for a short-lived OAuth access token."""
    key = load_service_account()
    now = int(time.time())
    claims = {
        "iss": key["client_email"],
        "scope": scope,
        "aud": key["token_uri"],
        "iat": now,
        "exp": now + TOKEN_LIFETIME_SECONDS,
    }
    assertion = jwt.encode(claims, key["private_key"], algorithm="RS256")
    try:
        response = http.post(
            key["token_uri"],
            data={"grant_type": JWT_GRANT, "assertion": assertion},
            timeout=30,
        )
    except requests.RequestException as exc:
        raise WorkbenchError(f"token request failed: {exc}") from None
    if response.status_code != 200:
        raise WorkbenchError(f"token request refused with HTTP {response.status_code}")
    return response.json()["access_token"]
