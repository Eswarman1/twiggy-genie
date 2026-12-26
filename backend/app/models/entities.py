from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship
from app.core.security import utcnow_naive
from app.db.database import Base
class User(Base):
    __tablename__ = "users"
    id = Column(String(64), primary_key=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    name = Column(String(120), nullable=False)
    city = Column(String(80), nullable=False, default="Bengaluru")
    address = Column(String(255), nullable=False, default="City Center")
    lat = Column(Float, nullable=False, default=12.9716)
    lng = Column(Float, nullable=False, default=77.5946)
    diet = Column(String(32), nullable=False, default="veg")  # veg | jain | eggetarian | nonveg
    allergens = Column(JSON, nullable=False, default=list)
    budget = Column(Integer, nullable=False, default=500)
    is_eval_user = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)
class Restaurant(Base):
    __tablename__ = "restaurants"
    id = Column(String(32), primary_key=True)  # R001..R120
    name = Column(String(200), nullable=False, index=True)
    city = Column(String(80), nullable=False, index=True)
    cuisine = Column(String(100), nullable=False, index=True)
    description = Column(Text, nullable=False, default="")
    lat = Column(Float, nullable=False)
    lng = Column(Float, nullable=False)
    rating = Column(Float, nullable=False, default=4.0)
    open_hours = Column(String(64), nullable=False, default="10:00-23:00")
    is_open = Column(Boolean, nullable=False, default=True)
    price_band = Column(Integer, nullable=False, default=2)
    dishes = relationship("Dish", back_populates="restaurant", cascade="all, delete-orphan")
class Dish(Base):
    __tablename__ = "dishes"
    id = Column(String(32), primary_key=True)  # D0001..D3000
    restaurant_id = Column(String(32), ForeignKey("restaurants.id"), nullable=False, index=True)
    name = Column(String(200), nullable=False, index=True)
    veg_type = Column(String(32), nullable=False, index=True)  # veg | egg | nonveg
    jain_friendly = Column(Boolean, nullable=False, default=False)
    spice_level = Column(Integer, nullable=False, default=2)  # 1..5
    allergens = Column(JSON, nullable=False, default=list)
    price = Column(Integer, nullable=False, index=True)
    prep_minutes = Column(Integer, nullable=False, default=15)
    rating = Column(Float, nullable=False, default=4.0)
    restaurant = relationship("Restaurant", back_populates="dishes")
class CartItem(Base):
    __tablename__ = "cart_items"
    id = Column(String(64), primary_key=True)
    user_id = Column(String(64), ForeignKey("users.id"), nullable=False, index=True)
    restaurant_id = Column(String(32), ForeignKey("restaurants.id"), nullable=False)
    dish_id = Column(String(32), ForeignKey("dishes.id"), nullable=False)
    quantity = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)
class OrderConfirmation(Base):
    __tablename__ = "order_confirmations"
    confirmation_id = Column(String(64), primary_key=True)
    user_id = Column(String(64), ForeignKey("users.id"), nullable=False, index=True)
    restaurant_id = Column(String(32), ForeignKey("restaurants.id"), nullable=False)
    cart_hash = Column(String(128), nullable=False)
    total_amount = Column(Integer, nullable=False)
    requires_high_value_confirm = Column(Boolean, nullable=False, default=False)
    expires_at = Column(DateTime, nullable=False)
    used = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)
class Order(Base):
    __tablename__ = "orders"
    id = Column(String(64), primary_key=True)
    user_id = Column(String(64), ForeignKey("users.id"), nullable=False, index=True)
    restaurant_id = Column(String(32), ForeignKey("restaurants.id"), nullable=False)
    restaurant_name = Column(String(200), nullable=False)
    items = Column(JSON, nullable=False, default=list)
    total_amount = Column(Integer, nullable=False)
    estimated_eta_minutes = Column(Integer, nullable=False)
    status = Column(String(32), nullable=False, default="PLACED", index=True)
    delivery_address = Column(String(255), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = Column(DateTime, nullable=False, default=utcnow_naive)
class ChatMessage(Base):
    __tablename__ = "chat_messages"
    id = Column(String(64), primary_key=True)
    user_id = Column(String(64), ForeignKey("users.id"), nullable=False, index=True)
    session_id = Column(String(64), nullable=False, index=True)
    role = Column(String(24), nullable=False)  # user | assistant
    content = Column(Text, nullable=False)
    tool_trace = Column(JSON, nullable=False, default=list)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)