"""D4.20: stopping the n8n execution of a cancelled batch (no database needed)."""
import httpx
import pytest

import config
import reviews


class _Response:
    def __init__(self, status_code: int, text: str = ""):
        self.status_code = status_code
        self.text = text


@pytest.fixture
def api_key(monkeypatch):
    monkeypatch.setattr(config, "N8N_API_KEY", "test-key")
    monkeypatch.setattr(config, "N8N_API_BASE_URL", "http://n8n:5678/api/v1")


def test_stop_calls_the_n8n_api(api_key, monkeypatch):
    calls = []

    def fake_post(url, headers, timeout):
        calls.append((url, headers))
        return _Response(200)

    monkeypatch.setattr(reviews.httpx, "post", fake_post)
    assert reviews._stop_execution("120") == "stopped"
    assert calls == [("http://n8n:5678/api/v1/executions/120/stop", {"X-N8N-API-KEY": "test-key"})]


@pytest.mark.parametrize("status", [404, 409])
def test_finished_execution_is_not_an_error(api_key, monkeypatch, status):
    monkeypatch.setattr(reviews.httpx, "post", lambda url, headers, timeout: _Response(status))
    assert reviews._stop_execution("120") == "not_running"


def test_n8n_error_blocks_the_cancel(api_key, monkeypatch):
    monkeypatch.setattr(reviews.httpx, "post", lambda url, headers, timeout: _Response(401, "unauthorized"))
    with pytest.raises(reviews.Upstream, match="401"):
        reviews._stop_execution("120")


def test_unreachable_n8n_blocks_the_cancel(api_key, monkeypatch):
    def fail(url, headers, timeout):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(reviews.httpx, "post", fail)
    with pytest.raises(reviews.Upstream, match="could not be reached"):
        reviews._stop_execution("120")


def test_missing_key(monkeypatch):
    monkeypatch.setattr(config, "N8N_API_KEY", "")
    with pytest.raises(reviews.Upstream, match="N8N_API_KEY"):
        reviews._stop_execution("120")
