from typing import Optional
from pydantic import BaseModel, Field
class AddToCartRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=20)
    replace_cart: bool = False
class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(ge=0, le=20)
class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    high_value_confirmed: bool = False