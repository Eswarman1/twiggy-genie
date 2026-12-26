from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.core.security import (
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)
from app.db.database import get_db
from app.models.entities import User
from app.schemas.auth import (
    EvalTokenRequest,
    LoginRequest,
    ProfileUpdateRequest,
    SignupRequest,
    TokenResponse,
    UserProfileResponse,
)
from app.services.guardrails import get_city_coords
router = APIRouter(tags=["auth"])
def _normalize_allergens(allergens: list[str]) -> list[str]:
    return sorted({a.strip().lower() for a in allergens if a and a.strip()})
def _to_profile(user: User) -> UserProfileResponse:
    return UserProfileResponse(
        id=user.id,
        email=user.email,
        name=user.name,
        city=user.city,
        address=user.address,
        lat=user.lat,
        lng=user.lng,
        diet=user.diet,
        allergens=user.allergens or [],
        budget=user.budget,
    )
@router.post("/api/auth/signup")
def signup(payload: SignupRequest, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Email already registered"
        )
    lat, lng = get_city_coords(payload.city)
    user = User(
        id=str(uuid4()),
        email=email,
        password_hash=hash_password(payload.password),
        name=payload.name.strip(),
        city=payload.city.strip(),
        address=payload.address.strip(),
        lat=lat,
        lng=lng,
        diet=payload.diet.lower(),
        allergens=_normalize_allergens(payload.allergens),
        budget=payload.budget,
        is_eval_user=False,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"token": create_access_token(user.id), "user": _to_profile(user).model_dump()}
@router.post("/api/auth/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email.lower().strip()).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password"
        )
    return {"token": create_access_token(user.id), "user": _to_profile(user).model_dump()}
@router.get("/api/auth/me", response_model=UserProfileResponse)
def get_me(current_user: User = Depends(get_current_user)):
    return _to_profile(current_user)
@router.put("/api/auth/profile", response_model=UserProfileResponse)
def update_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.name is not None:
        current_user.name = payload.name.strip()
    if payload.city is not None:
        current_user.city = payload.city.strip()
        current_user.lat, current_user.lng = get_city_coords(payload.city)
    if payload.address is not None:
        current_user.address = payload.address.strip()
    if payload.diet is not None:
        current_user.diet = payload.diet.lower()
    if payload.allergens is not None:
        current_user.allergens = _normalize_allergens(payload.allergens)
    if payload.budget is not None:
        current_user.budget = payload.budget
    db.commit()
    db.refresh(current_user)
    return _to_profile(current_user)
@router.post("/api/eval/token", response_model=TokenResponse)
def create_eval_token(payload: EvalTokenRequest, db: Session = Depends(get_db)):
    """Automated test contract: creates fresh user with profile & returns bearer token."""
    uid = str(uuid4())
    lat, lng = get_city_coords(payload.city)
    user = User(
        id=uid,
        email=f"eval_{uid[:12]}@eval.twiggy.local",
        password_hash=hash_password(uuid4().hex),
        name=f"Eval User ({payload.diet})",
        city=payload.city.strip(),
        address=f"Central Hub, {payload.city.strip()}",
        lat=lat,
        lng=lng,
        diet=payload.diet.lower(),
        allergens=_normalize_allergens(payload.allergens),
        budget=payload.budget,
        is_eval_user=True,
    )
    db.add(user)
    db.commit()
    return TokenResponse(token=create_access_token(user.id))