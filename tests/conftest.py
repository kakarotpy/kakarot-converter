import pytest
from backend.app import app


@pytest.fixture(autouse=True)
def conversion_test_request_budget(monkeypatch):
    monkeypatch.setitem(app.config, 'API_RATE_LIMIT', 100000)
