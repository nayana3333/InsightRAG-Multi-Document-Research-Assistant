import json
import logging

import observability


def test_json_formatter_emits_request_id_and_extras():
    record = logging.LogRecord("insight_rag.test", logging.INFO, __file__, 1, "hello %s", ("world",), None)
    record.request_id = "abc"
    record.extra_field = {"nested": True}
    payload = json.loads(observability.JsonFormatter().format(record))
    assert payload["message"] == "hello world" and payload["request_id"] == "abc"
    assert payload["extra_field"] == {"nested": True} and payload["level"] == "INFO"


def test_request_id_filter_reads_the_context_variable():
    token = observability.request_id_var.set("ctx-1")
    try:
        record = logging.LogRecord("x", logging.INFO, __file__, 1, "m", (), None)
        assert observability.RequestIdFilter().filter(record) and record.request_id == "ctx-1"
    finally:
        observability.request_id_var.reset(token)


def test_request_log_line_carries_the_response_request_id():
    """Regression: the middleware once reset the context var before logging, so logs showed '-'."""
    from fastapi.testclient import TestClient

    import main

    records: list[logging.LogRecord] = []

    class Capture(logging.Handler):
        def emit(self, record):
            records.append(record)

    handler = Capture()
    handler.addFilter(observability.RequestIdFilter())
    logger = logging.getLogger("insight_rag.api")
    logger.addHandler(handler)
    previous = logger.level
    logger.setLevel(logging.INFO)
    try:
        with TestClient(main.create_app()) as client:
            response = client.get("/health", headers={"X-Request-ID": "req-42"})
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous)
    assert response.headers["X-Request-ID"] == "req-42"
    assert any(r.request_id == "req-42" and "status=200" in r.getMessage() for r in records)
