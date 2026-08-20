from fastapi.testclient import TestClient

from app import main
from app.main import app


client = TestClient(app)


def test_health_returns_healthy_status(monkeypatch) -> None:
    monkeypatch.setattr(main, "is_database_connected", lambda: True)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "service": main.settings.app_name,
        "environment": main.settings.environment,
        "database": "connected",
    }


def test_health_returns_unhealthy_status_when_database_is_unavailable(monkeypatch) -> None:
    monkeypatch.setattr(main, "is_database_connected", lambda: False)

    response = client.get("/health")

    assert response.status_code == 503
    assert response.json() == {
        "status": "unhealthy",
        "service": main.settings.app_name,
        "environment": main.settings.environment,
        "database": "disconnected",
    }
