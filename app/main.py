import os
import re
import time
import asyncio
import secrets

from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Header, Depends
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, SecretStr

from app.bao import BaoClient, BaoError
from app.worker import JobManager


class ProviderRegistration(BaseModel):
    name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,62}$")
    provider: Literal["github", "google", "gitlab", "oidc"]
    client_id: str = Field(min_length=1, max_length=512)
    client_secret: SecretStr
    scopes: list[str] = Field(default_factory=list)
    issuer_url: str | None = None


@asynccontextmanager
async def lifespan(app):
    app.state.operator_key = os.environ["OPERATOR_API_KEY"]
    app.state.caller_key = os.environ["CALLER_API_KEY"]
    app.state.redirect_url = os.environ["REDIRECT_URL"]

    app.state.bao = BaoClient(
        os.environ["BAO_ADDR"],
        os.environ["BAO_TOKEN"],
    )

    app.state.providers = {}
    app.state.connections = {}
    app.state.connected = set()
    app.state.registry_lock = asyncio.Lock()

    app.state.jobs = JobManager(app.state.bao)
    await app.state.jobs.start()

    try:
        yield
    finally:
        await app.state.jobs.stop()
        await app.state.bao.close()


app = FastAPI(
    title="Integration Aggregator",
    version="1.0.0",
    lifespan=lifespan,
)


def authenticate(expected, supplied):
    if not supplied or not secrets.compare_digest(
        supplied.encode(), expected.encode()
    ):
        raise HTTPException(401, "Unauthorized")


def require_operator(x_api_key: str | None = Header(default=None)):
    authenticate(app.state.operator_key, x_api_key)


def require_caller(x_api_key: str | None = Header(default=None)):
    authenticate(app.state.caller_key, x_api_key)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    return JSONResponse(
        status_code=422,
        content={"detail": "Invalid request"},
    )


@app.exception_handler(BaoError)
async def bao_error(request, exc):
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": "OpenBao operation failed"},
    )


def credential_name(provider, user):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", provider):
        raise HTTPException(400, "Invalid provider")

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}", user):
        raise HTTPException(400, "Invalid user")

    return f"{provider}_{user}"


@app.get("/healthz")
async def health():
    return {"status": "healthy"}


@app.post(
    "/providers",
    status_code=201,
    dependencies=[Depends(require_operator)],
)
async def register_provider(body: ProviderRegistration):
    payload = {
        "provider": body.provider,
        "client_id": body.client_id,
        "client_secret": body.client_secret.get_secret_value(),
    }

    scopes = body.scopes

    if body.provider == "oidc":
        allowed = os.getenv("OIDC_ISSUER_URL")

        if not allowed or body.issuer_url != allowed:
            raise HTTPException(400, "OIDC issuer is not allowed")

        payload["provider_options"] = {
            "issuer_url": body.issuer_url
        }

        if not scopes:
            scopes = ["openid", "profile", "email", "offline_access"]

    async with app.state.registry_lock:
        if body.name in app.state.providers:
            raise HTTPException(409, "Provider already registered")

        await app.state.bao.call(
            "PUT",
            f"oauth2/servers/{body.name}",
            payload,
        )

        app.state.providers[body.name] = {
            "scopes": scopes,
        }

    return {
        "name": body.name,
        "status": "registered",
    }


@app.post(
    "/providers/{provider}/users/{user}/connect",
    dependencies=[Depends(require_caller)],
)
async def connect_user(provider: str, user: str):
    credential_name(provider, user)

    if provider not in app.state.providers:
        raise HTTPException(404, "Provider not registered")

    now = time.monotonic()

    expired = [
        key for key, item in app.state.connections.items()
        if item["expires_at"] <= now
    ]

    for key in expired:
        app.state.connections.pop(key, None)

    if len(app.state.connections) >= 1024:
        raise HTTPException(503, "Connection capacity exceeded")

    state = secrets.token_urlsafe(32)

    app.state.connections[state] = {
        "provider": provider,
        "user": user,
        "expires_at": now + 600,
    }

    try:
        result = await app.state.bao.call(
            "PUT",
            "oauth2/auth-code-url",
            {
                "server": provider,
                "state": state,
                "scopes": app.state.providers[provider]["scopes"],
                "redirect_url": app.state.redirect_url,
            },
        )

        if not result.get("url"):
            raise BaoError()

    except Exception:
        app.state.connections.pop(state, None)
        raise

    return {
        "authorization_url": result["url"],
        "state": state,
    }


@app.get("/callback")
async def callback(
    state: str,
    code: str | None = None,
    error: str | None = None,
):
    connection = app.state.connections.pop(state, None)

    if (
        not connection
        or connection["expires_at"] <= time.monotonic()
    ):
        raise HTTPException(400, "Invalid or expired state")

    if error or not code:
        raise HTTPException(400, "Authorization not completed")

    provider = connection["provider"]
    user = connection["user"]

    await app.state.bao.call(
        "PUT",
        f"oauth2/creds/{credential_name(provider, user)}",
        {
            "server": provider,
            "code": code,
            "redirect_url": app.state.redirect_url,
        },
    )

    app.state.connected.add((provider, user))

    return {
        "status": "connected",
        "provider": provider,
        "user": user,
    }


@app.get(
    "/requests/{request_id}",
    dependencies=[Depends(require_caller)],
)
async def poll_request(request_id: str):
    job = app.state.jobs.jobs.get(request_id)

    if not job:
        raise HTTPException(404, "Request not found or expired")

    if job.status == "completed":
        return {
            "request_id": request_id,
            "status": "completed",
            **job.result,
        }

    if job.status == "failed":
        return JSONResponse(
            status_code=job.error_code,
            content={
                "request_id": request_id,
                "status": "failed",
            },
        )

    return JSONResponse(
        status_code=202,
        content={
            "request_id": request_id,
            "status": job.status,
        },
    )


@app.get(
    "/{provider}/{user}",
    dependencies=[Depends(require_caller)],
)
async def retrieve_token(provider: str, user: str):
    credential = credential_name(provider, user)

    if (provider, user) not in app.state.connected:
        raise HTTPException(404, "User is not connected")

    try:
        request_id = app.state.jobs.submit(credential)
    except OverflowError:
        raise HTTPException(503, "Request queue is full")

    return JSONResponse(
        status_code=202,
        headers={"Location": f"/requests/{request_id}"},
        content={
            "request_id": request_id,
            "status": "pending",
        },
    )
