from statistics import fmean

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from uuid import uuid4

from app.database import get_db
from app.dependencies import get_current_user
from app.models import Address, Restaurant, User
from app.schemas import AddressCreate, EvalTokenRequest, LoginRequest, UserCreate
from app.security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/api", tags=["authentication"])
VALID_DIETS = {"veg", "nonveg", "jain", "eggetarian"}


def user_payload(user: User) -> dict:
    return {"id": user.id, "email": user.email, "full_name": user.full_name, "city": user.city, "diet": user.diet, "allergens": [a for a in user.allergens.split(";") if a], "default_budget": user.default_budget}


def token_payload(user: User) -> dict:
    token, _ = create_access_token(user.id)
    return {"token": token, "user": user_payload(user)}


@router.post("/auth/signup", status_code=201)
def signup(body: UserCreate, db: Session = Depends(get_db)) -> dict:
    if body.diet not in VALID_DIETS:
        raise HTTPException(422, "diet must be veg, nonveg, jain, or eggetarian")
    if db.scalar(select(User).where(User.email == body.email.lower())):
        raise HTTPException(409, "An account with this email already exists")
    user = User(email=body.email.lower(), full_name=body.full_name, password_hash=hash_password(body.password), city=body.city, diet=body.diet, allergens=";".join(body.allergens), default_budget=body.default_budget)
    db.add(user)
    db.commit()
    db.refresh(user)
    return token_payload(user)


@router.post("/auth/login")
def login(body: LoginRequest, db: Session = Depends(get_db)) -> dict:
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Email or password is incorrect")
    return token_payload(user)


@router.post("/eval/token")
def eval_token(body: EvalTokenRequest, db: Session = Depends(get_db)) -> dict:
    if body.diet not in VALID_DIETS:
        raise HTTPException(422, "diet must be veg, nonveg, jain, or eggetarian")
    email = f"eval-{uuid4().hex}@twiggy.invalid"
    user = User(email=email, full_name="Evaluation User", password_hash=hash_password(uuid4().hex), city=body.city, diet=body.diet, allergens=";".join(body.allergens), default_budget=body.budget)
    db.add(user)
    db.commit()
    db.refresh(user)
    city_restaurants = db.scalars(select(Restaurant).where(Restaurant.city.ilike(body.city))).all()
    if city_restaurants:
        db.add(Address(user_id=user.id, label="Evaluation", line1=f"Evaluation drop-off, {body.city}", city=body.city, lat=fmean(row.lat for row in city_restaurants), lng=fmean(row.lng for row in city_restaurants), is_default=True))
        db.commit()
    token, _ = create_access_token(user.id)
    return {"token": token}


@router.get("/users/me")
def me(user: User = Depends(get_current_user)) -> dict:
    return user_payload(user)


@router.patch("/users/me")
def update_me(body: dict, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    if "diet" in body:
        if body["diet"] not in VALID_DIETS:
            raise HTTPException(422, "diet must be veg, nonveg, jain, or eggetarian")
        user.diet = body["diet"]
    if "allergens" in body:
        if not isinstance(body["allergens"], list) or not all(isinstance(value, str) for value in body["allergens"]):
            raise HTTPException(422, "allergens must be a list of strings")
        user.allergens = ";".join(body["allergens"])
    if "default_budget" in body:
        value = body["default_budget"]
        if value is not None and (not isinstance(value, int) or value <= 0):
            raise HTTPException(422, "default_budget must be a positive integer or null")
        user.default_budget = value
    if "city" in body:
        user.city = str(body["city"])
    db.commit()
    db.refresh(user)
    return user_payload(user)


@router.get("/users/me/addresses")
def list_addresses(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(Address).where(Address.user_id == user.id).order_by(Address.id)).all()
    return [{"id": row.id, "label": row.label, "line1": row.line1, "city": row.city, "lat": row.lat, "lng": row.lng, "is_default": row.is_default} for row in rows]


@router.post("/users/me/addresses", status_code=201)
def add_address(body: AddressCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    if body.is_default:
        for existing in db.scalars(select(Address).where(Address.user_id == user.id)).all():
            existing.is_default = False
    if body.lat is None or body.lng is None:
        city_restaurants = db.scalars(select(Restaurant).where(Restaurant.city.ilike(body.city))).all()
        if city_restaurants:
            lat = fmean(row.lat for row in city_restaurants)
            lng = fmean(row.lng for row in city_restaurants)
        else:
            raise HTTPException(422, "Coordinates are unavailable for this city")
    else:
        lat = body.lat
        lng = body.lng
    address = Address(user_id=user.id, label=body.label, line1=body.line1, city=body.city, lat=lat, lng=lng, is_default=body.is_default)
    db.add(address)
    db.commit()
    db.refresh(address)
    return {"id": address.id, "label": address.label, "line1": address.line1, "city": address.city, "lat": address.lat, "lng": address.lng, "is_default": address.is_default}
