import httpx
import pytest
import respx

from myl_meta.client.auth import ENDPOINT, decrypt_jiatan
from myl_meta.client.graphql import AccessDenied, AuthExpired, GraphQLError, MylClient

QUERY = "query Ping { ping }"


def make_client(**kwargs) -> MylClient:
    kwargs.setdefault("unlimited", True)
    kwargs.setdefault("sleep", lambda _seconds: None)
    return MylClient(**kwargs)


@respx.mock
def test_execute_returns_the_data_block():
    respx.post(ENDPOINT).mock(return_value=httpx.Response(200, json={"data": {"ping": "pong"}}))
    assert make_client().execute(QUERY) == {"ping": "pong"}


@respx.mock
def test_execute_sends_access_headers():
    route = respx.post(ENDPOINT).mock(
        return_value=httpx.Response(200, json={"data": {"ping": "pong"}})
    )
    make_client(token="tok").execute(QUERY)
    sent = route.calls.last.request
    assert sent.headers["seck1"] == "bk1k3"
    assert sent.headers["authorization"] == "Bearer tok"
    assert "||" in decrypt_jiatan(sent.headers["jiatan"])


@respx.mock
def test_mithril_denied_raises_access_denied():
    respx.post(ENDPOINT).mock(
        return_value=httpx.Response(200, json={"code": "MITHRIL_DENIED", "message": "nope"})
    )
    with pytest.raises(AccessDenied):
        make_client().execute(QUERY)


@respx.mock
def test_unauthenticated_error_raises_auth_expired():
    respx.post(ENDPOINT).mock(
        return_value=httpx.Response(
            200,
            json={"errors": [{"message": "invalid token", "extensions": {"code": "UNAUTHENTICATED"}}]},
        )
    )
    with pytest.raises(AuthExpired):
        make_client().execute(QUERY)


@respx.mock
def test_other_graphql_errors_raise_graphql_error():
    respx.post(ENDPOINT).mock(
        return_value=httpx.Response(200, json={"errors": [{"message": "boom"}]})
    )
    with pytest.raises(GraphQLError):
        make_client().execute(QUERY)


@respx.mock
def test_retries_on_429_then_succeeds():
    respx.post(ENDPOINT).mock(
        side_effect=[
            httpx.Response(429),
            httpx.Response(200, json={"data": {"ping": "pong"}}),
        ]
    )
    assert make_client().execute(QUERY) == {"ping": "pong"}


@respx.mock
def test_gives_up_after_max_retries():
    respx.post(ENDPOINT).mock(return_value=httpx.Response(503))
    with pytest.raises(GraphQLError):
        make_client(max_retries=2).execute(QUERY)


@respx.mock
def test_401_with_non_graphql_body_raises_auth_expired():
    respx.post(ENDPOINT).mock(return_value=httpx.Response(401, text="Unauthorized"))
    with pytest.raises(AuthExpired):
        make_client().execute(QUERY)


@respx.mock
def test_403_raises_access_denied():
    respx.post(ENDPOINT).mock(return_value=httpx.Response(403, text="Forbidden"))
    with pytest.raises(AccessDenied):
        make_client().execute(QUERY)


@respx.mock
def test_400_with_html_body_raises_graphql_error_with_status_in_message():
    respx.post(ENDPOINT).mock(
        return_value=httpx.Response(400, text="<html><body>Bad Request</body></html>")
    )
    with pytest.raises(GraphQLError) as exc_info:
        make_client().execute(QUERY)
    assert "400" in str(exc_info.value)


@respx.mock
def test_message_mentioning_token_without_unauthenticated_code_is_graphql_error():
    respx.post(ENDPOINT).mock(
        return_value=httpx.Response(
            200,
            json={"errors": [{"message": "invalid token in filter expression"}]},
        )
    )
    with pytest.raises(GraphQLError) as exc_info:
        make_client().execute(QUERY)
    assert not isinstance(exc_info.value, AuthExpired)


@respx.mock
def test_500_is_still_retried_and_not_swallowed_by_status_guard():
    respx.post(ENDPOINT).mock(
        side_effect=[
            httpx.Response(500),
            httpx.Response(200, json={"data": {"ping": "pong"}}),
        ]
    )
    assert make_client().execute(QUERY) == {"ping": "pong"}


@respx.mock
def test_retries_on_network_error_then_succeeds():
    """El except httpx.HTTPError (fallos de transporte: timeouts, conexion
    rechazada, DNS, etc.) nunca se ejercitaba: todos los tests de retry de
    arriba disparan por status code, no por una excepcion de transporte."""
    respx.post(ENDPOINT).mock(
        side_effect=[
            httpx.ConnectError("fallo de conexion simulado"),
            httpx.Response(200, json={"data": {"ping": "pong"}}),
        ]
    )
    assert make_client().execute(QUERY) == {"ping": "pong"}


@respx.mock
def test_gives_up_after_max_retries_on_persistent_network_error():
    respx.post(ENDPOINT).mock(
        side_effect=httpx.ConnectError("fallo de conexion simulado")
    )
    with pytest.raises(GraphQLError) as exc_info:
        make_client(max_retries=2).execute(QUERY)
    assert "fallo de red tras 3 intentos" in str(exc_info.value)


@respx.mock
def test_rate_limiter_is_wired_into_execute():
    respx.post(ENDPOINT).mock(return_value=httpx.Response(200, json={"data": {"ping": "pong"}}))
    slept = []
    client = MylClient(rate_per_sec=1.0, sleep=slept.append)
    client.execute(QUERY)
    client.execute(QUERY)
    assert slept
