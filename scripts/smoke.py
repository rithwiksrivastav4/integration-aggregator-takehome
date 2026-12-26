import json
import os
import sys
import time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx

BASE = "http://localhost:8000"
ISSUER = "http://dex.integration.svc.cluster.local:5556/dex"

OPERATOR = {
    "x-api-key": os.environ["OPERATOR_API_KEY"]
}

CALLER = {
    "x-api-key": os.environ["CALLER_API_KEY"]
}

credentials = json.load(sys.stdin)


class LoginForm(HTMLParser):
    def __init__(self):
        super().__init__()
        self.action = None
        self.hidden = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)

        if tag == "form":
            self.action = attrs.get("action", "")

        if tag == "input" and attrs.get("type") == "hidden":
            if "name" in attrs:
                self.hidden[attrs["name"]] = attrs.get("value", "")


def check(response, expected, step):
    if response.status_code != expected:
        raise SystemExit(
            f"FAIL: {step}: HTTP {response.status_code}"
        )

    print(f"PASS: {step}: HTTP {expected}")


def allowed_url(url):
    parsed = urlsplit(url)

    if (
        parsed.scheme == "http"
        and parsed.netloc == urlsplit(ISSUER).netloc
        and parsed.path.startswith("/dex/")
    ):
        return True

    return (
        parsed.scheme == "http"
        and parsed.netloc == "localhost:8000"
        and parsed.path == "/callback"
    )


def follow(client, response):
    for _ in range(10):
        if response.status_code not in (301, 302, 303):
            return response

        target = urljoin(
            str(response.url),
            response.headers["location"]
        )

        if not allowed_url(target):
            raise SystemExit("FAIL: Unexpected redirect")

        response = client.get(target)

    raise SystemExit("FAIL: Too many redirects")


def main():
    with httpx.Client(
        timeout=45,
        trust_env=False,
        follow_redirects=False
    ) as client:

        check(
            client.get(f"{BASE}/healthz"),
            200,
            "API health"
        )

        registration = client.post(
            f"{BASE}/providers",
            headers=OPERATOR,
            json={
                "name": "dex",
                "provider": "oidc",
                "client_id": "integration-aggregator",
                "client_secret": credentials["client_secret"],
                "issuer_url": ISSUER,
                "scopes": [
                    "openid",
                    "profile",
                    "email",
                    "offline_access"
                ]
            }
        )

        if registration.status_code == 409:
            print("Dex already registered; verifying existing provider")
        else:
            check(registration, 201, "Provider registration")

        connection = client.post(
            f"{BASE}/providers/dex/users/testuser/connect",
            headers=CALLER
        )

        check(connection, 200, "Connection initialized")

        auth_url = connection.json()["authorization_url"]

        if not allowed_url(auth_url):
            raise SystemExit("FAIL: Unexpected authorization URL")

        login_page = follow(client, client.get(auth_url))
        check(login_page, 200, "Dex login page")

        form = LoginForm()
        form.feed(login_page.text)

        if form.action is None:
            raise SystemExit("FAIL: Dex login form not found")

        login_url = urljoin(str(login_page.url), form.action)

        if (
            not allowed_url(login_url)
            or urlsplit(login_url).netloc != urlsplit(ISSUER).netloc
        ):
            raise SystemExit("FAIL: Unexpected login destination")

        login_result = client.post(
            login_url,
            data={
                **form.hidden,
                "login": "test@example.com",
                "password": credentials["password"]
            }
        )

        callback = follow(client, login_result)

        check(callback, 200, "OAuth callback")

        if urlsplit(str(callback.url)).path != "/callback":
            raise SystemExit("FAIL: Callback was not reached")

        if callback.json().get("status") != "connected":
            raise SystemExit("FAIL: OAuth connection unsuccessful")

        token_request = client.get(
            f"{BASE}/dex/testuser",
            headers=CALLER
        )

        check(token_request, 202, "Asynchronous token request")

        request_id = token_request.json()["request_id"]

        if token_request.headers.get("location") != f"/requests/{request_id}":
            raise SystemExit("FAIL: Invalid Location header")

        for _ in range(60):
            result = client.get(
                f"{BASE}/requests/{request_id}",
                headers=CALLER
            )

            if result.status_code == 200:
                data = result.json()

                if (
                    data.get("status") == "completed"
                    and data.get("access_token")
                ):
                    print("PASS: Token polling: HTTP 200")
                    print("PASS: Access token received")
                    print("END-TO-END SMOKE TEST PASSED")
                    return

                raise SystemExit("FAIL: Token retrieval incomplete")

            if result.status_code != 202:
                raise SystemExit(
                    f"FAIL: Polling HTTP {result.status_code}"
                )

            time.sleep(0.5)

        raise SystemExit("FAIL: Token polling timed out")


try:
    main()
except httpx.HTTPError as error:
    raise SystemExit(
        f"FAIL: HTTP communication: {type(error).__name__}"
    ) from None
