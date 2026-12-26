from typing import Literal, Optional
from pydantic import BaseModel, Field
DietType = Literal["veg", "jain", "eggetarian", "nonveg"]
class SignupRequest(BaseModel):
    email: str
    password: str = Field(min_length=4)
    name: str
    city: str = "Bengaluru"
    address: str = "Indiranagar, 100 Feet Road"
    diet: DietType = "veg"
    allergens: list[str] = Field(default_factory=list)
    budget: int = Field(default=500, ge=50)
class LoginRequest(BaseModel):
    email: str
    password: str
class ProfileUpdateRequest(BaseModel):
    name: Optional[str] = None
    city: Optional[str] = None
    address: Optional[str] = None
    diet: Optional[DietType] = None
    allergens: Optional[list[str]] = None
    budget: Optional[int] = Field(default=None, ge=50)
class EvalTokenRequest(BaseModel):
    diet: DietType = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    budget: int = Field(default=500, ge=1)
class TokenResponse(BaseModel):
    token: str
class UserProfileResponse(BaseModel):
    id: str
    email: str
    name: str
    city: str
    address: str
    lat: float
    lng: float
    diet: str
    allergens: list[str]
    budget: int