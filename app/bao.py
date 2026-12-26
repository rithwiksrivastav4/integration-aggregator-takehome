import httpx


class BaoError(Exception):
    def __init__(self, status_code=502):
        self.status_code = status_code
        super().__init__("OpenBao request failed")


class BaoClient:
    def __init__(self, address: str, token: str):
        self.client = httpx.AsyncClient(
            base_url=f"{address.rstrip('/')}/v1/",
            headers={"X-Vault-Token": token},
            timeout=45.0,
            trust_env=False,
        )

    async def call(self, method, path, payload=None):
        try:
            response = await self.client.request(
                method, path, json=payload
            )
        except httpx.RequestError:
            raise BaoError(503) from None

        if response.is_error:
            status = 404 if response.status_code == 404 else 502
            raise BaoError(status)

        if not response.content:
            return {}

        try:
            return response.json().get("data") or {}
        except (ValueError, AttributeError):
            raise BaoError() from None

    async def close(self):
        await self.client.aclose()
