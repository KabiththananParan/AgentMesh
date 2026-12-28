from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app


def test_configured_frontend_origin_passes_cors_preflight():
    client = TestClient(app)
    for origin in settings.cors_origins:
        response = client.options(
            "/api/v1/health",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )

        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == origin
        assert "authorization" in response.headers[
            "access-control-allow-headers"
        ].lower()
