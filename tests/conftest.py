import os

import pytest

# Force in-memory store before app imports bind anything environment-sensitive.
os.environ["USE_LOCAL_STORE"] = "1"
os.environ["TRAIN_PROVIDER"] = "mock"
os.environ.setdefault("MOCK_SCENARIO", "on_time")
os.environ["FOGLINE_DISABLE_BEDROCK"] = "1"


@pytest.fixture(autouse=True)
def _fresh_repo():
    from app.repo import reset_local_repository

    reset_local_repository()
    yield
    reset_local_repository()


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)
