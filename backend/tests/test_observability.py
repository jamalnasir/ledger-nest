import json
import logging

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from tests.helpers import register


def test_every_answer_carries_a_request_id(client: TestClient) -> None:
    first = client.get("/api/health")
    assert len(first.headers["x-request-id"]) == 16
    # One that the caller sent is kept, unless it is not an id at all.
    assert (
        client.get("/api/health", headers={"X-Request-ID": "trace-12345678"}).headers[
            "x-request-id"
        ]
        == "trace-12345678"
    )
    odd = client.get("/api/health", headers={"X-Request-ID": 'x" injected'})
    assert odd.headers["x-request-id"] != 'x" injected'


def test_requests_are_logged_without_what_was_typed(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    ada = register(client, "ada@example.com")
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="ledgernest.access"):
        client.get("/api/v1/ledger/journal-entries/999?secret=value", headers=ada.headers)
        client.get("/api/health")
    lines = [json.loads(record.message) for record in caplog.records]
    assert len(lines) == 1  # health checks are not logged
    assert lines[0]["route"] == "/api/v1/ledger/journal-entries/{entry_id}"
    assert (lines[0]["method"], lines[0]["status"]) == ("GET", 404)
    assert "secret" not in caplog.text and "999" not in caplog.text


def test_metrics_need_their_token(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    assert client.get("/api/metrics").status_code == 404
    monkeypatch.setenv("METRICS_TOKEN", "a-long-monitoring-token")
    get_settings.cache_clear()
    try:
        assert client.get("/api/metrics").status_code == 404
        assert (
            client.get("/api/metrics", headers={"Authorization": "Bearer wrong"}).status_code == 404
        )
        client.get("/api/v1/auth/demo-accounts")
        answer = client.get(
            "/api/metrics", headers={"Authorization": "Bearer a-long-monitoring-token"}
        )
        assert answer.status_code == 200
        assert (
            'ledgernest_requests_total{method="GET",route="/api/v1/auth/demo-accounts",status="200"}'
            in answer.text
        )
        assert "ledgernest_request_seconds_bucket" in answer.text
        assert "ledgernest_requests_in_progress" in answer.text
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
