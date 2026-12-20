import os

import pytest
from cryptography.fernet import Fernet

# Force in-memory store before app imports bind anything environment-sensitive.
os.environ["USE_LOCAL_STORE"] = "1"
os.environ["TRAIN_PROVIDER"] = "mock"
os.environ.setdefault("MOCK_SCENARIO", "on_time")
os.environ["FOGLINE_DISABLE_BEDROCK"] = "1"
os.environ["JWT_SECRET"] = "test-jwt-secret-not-for-production-use"
os.environ["FERNET_KEY"] = Fernet.generate_key().decode()


@pytest.fixture(autouse=True)
def _fresh_repo():
    from app.repo import reset_local_repository
    from app.users import reset_local_users

    reset_local_repository()
    reset_local_users()
    yield
    reset_local_repository()
    reset_local_users()


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


@pytest.fixture
def auth_headers(client):
    res = client.post(
        "/auth/register",
        json={"email": "traveller@example.com", "password": "password123"},
    )
    assert res.status_code == 201, res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
