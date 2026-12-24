import os
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

import pytest
import secrets
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from types import SimpleNamespace

from app.auth import digest
from app.db import Base, SessionLocal, engine
from app.models import User
from app.mcp_server import user_from, run


@pytest.fixture(autouse=True)
def create_tables():
    Base.metadata.create_all(engine)


def make_user():
    token = secrets.token_urlsafe(32)
    with SessionLocal() as session:
        user = User(
            email=f"mcp-{token[:12]}@example.com",
            password_hash=None,
            token_hash=digest(token),
            diet="veg",
            allergens=[],
            city="Kolkata",
            lat=22.57,
            lng=88.36,
            budget=500,
        )
        session.add(user)
        session.commit()
        return token, user.id


@pytest.mark.parametrize("header", ["", "token", "Basic abc", "Bearer"])
def test_mcp_rejects_missing_or_malformed_authorization(header):
    with pytest.raises(HTTPException) as error:
        user_from(header)
    assert error.value.status_code == 401


def test_mcp_rejects_invalid_bearer_token():
    with pytest.raises(HTTPException) as error:
        user_from("Bearer invalid-token")
    assert error.value.status_code == 401


def test_mcp_resolves_valid_bearer_token_to_user():
    token, user_id = make_user()
    user = user_from(f"Bearer {token}")
    assert user.id == user_id


def test_mcp_tool_runner_passes_authenticated_user_to_operation():
    token, user_id = make_user()
    ctx = SimpleNamespace(headers={"authorization": f"Bearer {token}"})

    result = run(ctx, lambda user, value: (user.id, value), "safe")

    assert result == (user_id, "safe")


def test_mcp_tool_runner_rejects_unauthenticated_context():
    ctx = SimpleNamespace(headers={})
    with pytest.raises(HTTPException) as error:
        run(ctx, lambda user: "should not run")
    assert error.value.status_code == 401
