from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.dependencies import CurrentUser
from src.auth.service import LoginDto, RegisterDto, get_me, login, register
from src.config import settings
from src.database import get_db

router = APIRouter(prefix="/auth", tags=["auth"])

_COOKIE_MAX_AGE = settings.JWT_EXPIRES_DAYS * 24 * 60 * 60


@router.post("/register", status_code=201)
async def register_handler(
    dto: RegisterDto, response: Response, db: AsyncSession = Depends(get_db)
):
    token = await register(dto, db)
    response.set_cookie(
        "token",
        token,
        httponly=True,
        samesite="lax",
        secure=(settings.ENVIRONMENT == "production"),
        max_age=_COOKIE_MAX_AGE,
    )
    return {"message": "Registered successfully"}


@router.post("/login")
async def login_handler(dto: LoginDto, response: Response, db: AsyncSession = Depends(get_db)):
    token = await login(dto, db)
    response.set_cookie(
        "token",
        token,
        httponly=True,
        samesite="lax",
        secure=(settings.ENVIRONMENT == "production"),
        max_age=_COOKIE_MAX_AGE,
    )
    return {"message": "Logged in"}


@router.post("/logout")
async def logout_handler(response: Response):
    response.delete_cookie("token")
    return {"message": "Logged out"}


@router.get("/me")
async def me_handler(user: CurrentUser, db: AsyncSession = Depends(get_db)):
    return await get_me(user.id, db)
