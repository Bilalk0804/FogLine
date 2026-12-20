"""Auth routes and JWT dependency."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, EmailStr, Field

from app.security import (
    create_access_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.users import get_user_repository

router = APIRouter(prefix="/auth", tags=["auth"])
_bearer = HTTPBearer(auto_error=False)


class AuthCredentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: str
    email: str


class AuthUser(BaseModel):
    user_id: str
    email: str


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> AuthUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_token(credentials.credentials)
    sub = payload.get("sub")
    email = payload.get("email")
    if not sub or not email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid token claims",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return AuthUser(user_id=str(sub), email=str(email))


@router.post("/register", response_model=TokenResponse, status_code=201)
def register(body: AuthCredentials) -> TokenResponse:
    repo = get_user_repository()
    try:
        user = repo.create_user(str(body.email), hash_password(body.password))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    token = create_access_token(subject=user.user_id, email=user.email)
    return TokenResponse(access_token=token, user_id=user.user_id, email=user.email)


@router.post("/login", response_model=TokenResponse)
def login(body: AuthCredentials) -> TokenResponse:
    repo = get_user_repository()
    user = repo.get_by_email(str(body.email))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="invalid email or password")
    token = create_access_token(subject=user.user_id, email=user.email)
    return TokenResponse(access_token=token, user_id=user.user_id, email=user.email)
