"""Local transport checks plus explicitly selected live integration checks."""

import pytest
import requests

from common.models.local_model_client import LocalModelClient


@pytest.mark.parametrize("url", ["https://api.openai.com", "http://example.com:8080",
                                 "http://127.0.0.1@example.com", "http://127.0.0.1:8080?secret=1"])
def test_reject_remote_endpoints(model_settings, url):
    with pytest.raises(ValueError):
        LocalModelClient(model_settings.model_copy(update={"base_url": url}))


def test_ignore_environment_proxy(model_settings, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://example.com:1234")
    client = LocalModelClient(model_settings)
    assert client.session.trust_env is False
    client.close()


def test_failed_model_request_is_logged(model_settings, event_logger, monkeypatch):
    client = LocalModelClient(model_settings)
    def fail(*args, **kwargs):
        raise requests.ConnectionError("Controlled unit test failure")
    monkeypatch.setattr(client.session, "request", fail)
    with pytest.raises(requests.ConnectionError):
        client.chat([{"role": "user", "content": "test"}], logger=event_logger)
    assert '"event_type": "model_request_failed"' in event_logger.path.read_text()
    client.close()


def test_refuse_redirects(model_settings, monkeypatch):
    client = LocalModelClient(model_settings)
    def redirect(*args, **kwargs):
        assert kwargs["allow_redirects"] is False
        response = requests.Response()
        response.status_code = 302
        response.headers["Location"] = "https://example.com"
        return response
    monkeypatch.setattr(client.session, "request", redirect)
    with pytest.raises(ValueError, match="redirects"):
        client.health()
    client.close()


def test_structured_output_is_opt_in_and_logged(model_settings, event_logger, monkeypatch):
    import json
    from experiments.experiment_002_stateful_multi_agent.routing import routing_response_schema
    client = LocalModelClient(model_settings)
    payloads = []
    def response(method, route, **kwargs):
        payloads.append(kwargs["json"])
        return {"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "{}"}}]}
    monkeypatch.setattr(client, "_request", response)
    client.chat([{"role": "user", "content": "hello"}], logger=event_logger)
    assert "response_format" not in payloads[0]
    schema = routing_response_schema()
    client.chat([{"role": "user", "content": "hello"}], logger=event_logger, response_schema=schema)
    assert payloads[1]["response_format"] == {"type": "json_object", "schema": schema}
    events = [json.loads(line) for line in event_logger.path.read_text().splitlines()]
    assert events[2]["details"]["request"]["response_format"]["schema"] == schema
    client.close()


@pytest.mark.integration
def test_local_endpoint_responds(model_settings):
    client = LocalModelClient(model_settings)
    try:
        assert client.health()["status"] == "ok"
        assert client.server_info()["props"]["total_slots"] == 1
    finally:
        client.close()
