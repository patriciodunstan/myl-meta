from myl_meta.client.auth import (
    DEFAULT_ORIGIN,
    build_headers,
    build_jiatan,
    decrypt_jiatan,
)


def test_jiatan_roundtrip_contains_origin_and_timestamp():
    token = build_jiatan("https://torneos.myl.cl", 1754496000000)
    assert decrypt_jiatan(token) == "https://torneos.myl.cl||1754496000000"


def test_jiatan_is_deterministic_for_the_same_timestamp():
    assert build_jiatan(DEFAULT_ORIGIN, 42) == build_jiatan(DEFAULT_ORIGIN, 42)


def test_jiatan_changes_with_the_timestamp():
    assert build_jiatan(DEFAULT_ORIGIN, 1) != build_jiatan(DEFAULT_ORIGIN, 2)


def test_headers_carry_every_field_the_spa_sends():
    headers = build_headers(token="abc123", now_ms=1754496000000)
    assert headers["app-referer"] == DEFAULT_ORIGIN
    assert headers["seck1"] == "bk1k3"
    assert headers["authorization"] == "Bearer abc123"
    assert decrypt_jiatan(headers["jiatan"]).startswith(DEFAULT_ORIGIN)


def test_headers_without_token_send_empty_authorization():
    assert build_headers(now_ms=1).get("authorization") == ""


def test_user_agent_identifies_the_project():
    assert "myl-meta" in build_headers(now_ms=1)["user-agent"]
