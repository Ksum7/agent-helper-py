from datetime import UTC, datetime, timedelta

import jwt
from fastapi import HTTPException, status
from passlib.context import CryptContext
from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.models import User

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


class RegisterDto(BaseModel):
    email: EmailStr
    password: str


class LoginDto(BaseModel):
    email: EmailStr
    password: str


def _sign_token(user_id: str, email: str) -> str:
    expire = datetime.now(UTC) + timedelta(days=settings.JWT_EXPIRES_DAYS)
    return jwt.encode(
        {"sub": user_id, "email": email, "exp": expire},
        settings.JWT_SECRET,
        algorithm="HS256",
    )


async def register(dto: RegisterDto, db: AsyncSession) -> str:
    result = await db.execute(select(User).where(User.email == dto.email))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already in use")

    hashed = pwd_context.hash(dto.password)
    user = User(email=dto.email, password=hashed)
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return _sign_token(user.id, user.email)


async def login(dto: LoginDto, db: AsyncSession) -> str:
    result = await db.execute(select(User).where(User.email == dto.email))
    user = result.scalar_one_or_none()
    if not user or not pwd_context.verify(dto.password, user.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials"
        )
    return _sign_token(user.id, user.email)


async def get_me(user_id: str, db: AsyncSession) -> dict:
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return {"id": user.id, "email": user.email, "createdAt": user.created_at}
