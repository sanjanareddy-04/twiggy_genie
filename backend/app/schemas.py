from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(min_length=1, max_length=160)
    city: str
    diet: str = "veg"
    allergens: list[str] = []
    default_budget: int | None = Field(default=None, gt=0)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class EvalTokenRequest(BaseModel):
    diet: str
    allergens: list[str] = []
    city: str
    budget: int | None = Field(default=None, gt=0)


class AddressCreate(BaseModel):
    label: str = "Home"
    line1: str
    city: str
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    is_default: bool = False


class CartAddRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=50)
    allergens: list[str] = []


class CartQuantityRequest(BaseModel):
    quantity: int = Field(ge=1, le=50)


class PreviewRequest(BaseModel):
    address_id: int | None = None


class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    payment_attempt_id: str
    address_id: int | None = None
    additional_approval: bool = False


class GenieMessage(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    history: list[dict[str, str]] = []


class Model(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class GroupCreate(BaseModel):
    name: str = Field(default="Office feast", min_length=1, max_length=160)


class GroupCartAddRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=50)


class PaymentInitRequest(BaseModel):
    confirmation_id: str
    method: str = Field(pattern="^(CARD|DEBIT|UPI|COD)$")
    upi_mode: str = Field(default="qr", pattern="^(qr|collect)$")
    address_id: int | None = None
    additional_approval: bool = False


class PaymentVerifyRequest(BaseModel):
    razorpay_order_id: str = Field(min_length=8, max_length=64)
    razorpay_payment_id: str = Field(min_length=8, max_length=64)
    razorpay_signature: str = Field(min_length=32, max_length=128)


class PaymentCollectionRequest(BaseModel):
    collected: bool = True
