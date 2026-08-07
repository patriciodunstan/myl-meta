import httpx
import pytest
import respx

from myl_meta.client.auth import ENDPOINT, decrypt_jiatan
from myl_meta.client.graphql import AccessDenied, AuthExpired, GraphQLError, MylClient

QUERY = "query Ping { ping }"


def make_client(**kwargs) -> MylClient:
    kwargs.setdefault("rate_per_sec", 0)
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
