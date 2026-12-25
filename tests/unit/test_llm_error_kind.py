"""S22: a provider stop gets a coarse, safe `error_kind` from the exception type and HTTP status
only, never from the message text (stub exceptions, no network)."""

import pytest

from app.llm.providers import ProviderFailed, RateLimited, error_kind


def status_exc(code, where="status_code"):
    exc = Exception("Bearer sk-live-123 overloaded rate limit timeout")  # text is ignored
    if where == "response":
        exc.response = type("R", (), {"status_code": code})()
    else:
        setattr(exc, where, code)
    return exc


@pytest.mark.parametrize(
    ("code", "kind"),
    [(503, "overloaded"), (529, "overloaded"), (429, "rate_limited"), (401, "auth"),
     (403, "auth"), (400, "bad_request"), (404, "bad_request"), (422, "bad_request"),
     (500, "other"), (502, "other")],
)  # fmt: skip
@pytest.mark.parametrize("where", ["status_code", "response", "code"])
def test_status_code_decides(code, kind, where):
    assert error_kind(status_exc(code, where)) == kind


class APITimeoutError(Exception):
    pass


class DeadlineExceeded(Exception):
    code = 504


class APIConnectionError(Exception):
    pass


class ConnectTimeout(APIConnectionError):  # a timeout while connecting is a timeout
    pass


@pytest.mark.parametrize(
    ("exc", "kind"),
    [
        (TimeoutError(), "timeout"),
        (APITimeoutError(), "timeout"),
        (DeadlineExceeded(), "timeout"),
        (ConnectTimeout(), "timeout"),
        (ConnectionRefusedError(), "network"),
        (APIConnectionError(), "network"),
        (ValueError("503 Service Unavailable"), "other"),  # a code in the text is not read
        (Exception("connection timeout"), "other"),
    ],
)
def test_exception_type_decides(exc, kind):
    assert error_kind(exc) == kind


def test_our_own_stops():
    assert error_kind(None) is None
    assert error_kind(RateLimited("all LLM providers are rate limited")) == "rate_limited"
    failed = ProviderFailed("gemini:ServerError")
    assert error_kind(failed) == "other"  # no label recorded
    failed.error_kind = "overloaded"
    assert error_kind(failed) == "overloaded"


def test_bool_is_not_a_status():
    exc = Exception()
    exc.status_code = True
    assert error_kind(exc) == "other"
