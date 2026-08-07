"""Cliente GraphQL de api2.myl.cl. Unico modulo que habla HTTP."""
import time
from collections.abc import Callable
from typing import Any

import httpx

from myl_meta.client.auth import DEFAULT_ORIGIN, ENDPOINT, build_headers
from myl_meta.client.ratelimit import RateLimiter

RETRY_STATUS = {429, 500, 502, 503, 504}


class GraphQLError(RuntimeError):
    """Error irrecuperable al consultar la API."""


class AccessDenied(GraphQLError):
    """El gate de headers rechazo la peticion: el esquema de acceso cambio."""


class AuthExpired(GraphQLError):
    """El Bearer token venc[o o es invalido."""


class MylClient:
    def __init__(
        self,
        endpoint: str = ENDPOINT,
        origin: str = DEFAULT_ORIGIN,
        token: str | None = None,
        rate_per_sec: float = 1.0,
        max_retries: int = 5,
        http: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        unlimited: bool = False,
    ) -> None:
        self._endpoint = endpoint
        self._origin = origin
        self._token = token
        self._max_retries = max_retries
        self._sleep = sleep
        self._http = http or httpx.Client(timeout=30.0)
        self._limiter = RateLimiter(rate_per_sec, sleep=sleep, unlimited=unlimited)

    def execute(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = {"query": query, "variables": variables or {}}
        last_status: int | None = None
        for attempt in range(self._max_retries + 1):
            self._limiter.wait()
            headers = build_headers(self._origin, self._token)
            try:
                response = self._http.post(self._endpoint, json=payload, headers=headers)
            except httpx.HTTPError as exc:
                if attempt == self._max_retries:
                    raise GraphQLError(f"fallo de red tras {attempt + 1} intentos: {exc}") from exc
                self._sleep(2**attempt)
                continue
            if response.status_code in RETRY_STATUS:
                last_status = response.status_code
                if attempt == self._max_retries:
                    break
                self._sleep(2**attempt)
                continue
            return self._parse(response)
        raise GraphQLError(f"la API respondio {last_status} tras {self._max_retries + 1} intentos")

    @classmethod
    def _parse(cls, response: httpx.Response) -> dict[str, Any]:
        if response.status_code == 401:
            raise AuthExpired(cls._status_message(response))
        if response.status_code == 403:
            raise AccessDenied(cls._status_message(response))
        if not 200 <= response.status_code < 300:
            raise GraphQLError(cls._status_message(response))
        try:
            body = response.json()
        except ValueError as exc:
            raise GraphQLError(cls._status_message(response)) from exc
        return cls._unwrap(body)

    @staticmethod
    def _status_message(response: httpx.Response) -> str:
        snippet = response.text[:200]
        return f"HTTP {response.status_code}: {snippet}"

    @staticmethod
    def _unwrap(body: dict[str, Any]) -> dict[str, Any]:
        code = body.get("code")
        if code == "MITHRIL_DENIED":
            raise AccessDenied(body.get("message") or "acceso denegado por el gate de headers")
        if code:
            raise GraphQLError(f"{code}: {body.get('error') or body.get('message')}")
        errors = body.get("errors") or []
        for error in errors:
            extensions = error.get("extensions") or {}
            message = error.get("message", "")
            if extensions.get("code") == "UNAUTHENTICATED":
                raise AuthExpired(message)
        if errors:
            raise GraphQLError(str(errors))
        return body["data"]
