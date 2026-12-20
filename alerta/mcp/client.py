from typing import Any

import httpx

from alerta.mcp.compat import ToolError
from alerta.mcp.config import ALERTA_API_KEY, ALERTA_ENDPOINT


class AlertaApiError(ToolError):
    pass


def _error_message(resp: httpx.Response) -> str:
    try:
        body = resp.json()
    except ValueError:
        body = None
    if isinstance(body, dict) and body.get('message'):
        return str(body['message'])
    return resp.text[:200]


class AlertaClient:

    def __init__(self, base_url: str = ALERTA_ENDPOINT, api_key: str = ALERTA_API_KEY):
        headers = {}
        if api_key:
            headers['X-API-Key'] = api_key
        self.client = httpx.AsyncClient(
            base_url=base_url.rstrip('/'),
            headers=headers,
            timeout=30.0,
        )

    async def _send(self, method: str, path: str, check: bool = True, **kwargs: Any) -> httpx.Response:
        send = getattr(self.client, method)
        try:
            resp = await send(path, **kwargs)
        except httpx.RequestError as e:
            raise AlertaApiError(f'{method.upper()} {path} failed: {e}') from e
        if check:
            try:
                resp.raise_for_status()
            except httpx.HTTPStatusError as e:
                raise AlertaApiError(f'{method.upper()} {path} returned {resp.status_code}: {_error_message(resp)}') from e
        return resp

    async def get(self, path: str, params: dict | list | None = None) -> dict[str, Any]:
        resp = await self._send('get', path, params=params)
        return resp.json()

    async def get_text(self, path: str) -> tuple[str, int]:
        resp = await self._send('get', path, check=False)
        return resp.text, resp.status_code

    async def post(self, path: str, json: dict | None = None) -> tuple[dict[str, Any], int]:
        resp = await self._send('post', path, json=json)
        return resp.json(), resp.status_code

    async def put(self, path: str, json: dict | None = None, params: dict | list | None = None) -> dict[str, Any]:
        resp = await self._send('put', path, json=json, params=params)
        return resp.json()

    async def delete(self, path: str, params: dict | list | None = None) -> dict[str, Any]:
        resp = await self._send('delete', path, params=params)
        return resp.json()

    async def close(self):
        await self.client.aclose()
