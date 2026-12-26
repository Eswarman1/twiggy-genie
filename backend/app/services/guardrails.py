import math
import re
from typing import Tuple
from app.models.entities import Dish, Restaurant, User
CITY_COORDS: dict[str, tuple[float, float]] = {
    "bengaluru": (12.9716, 77.5946),
    "bangalore": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
}
ALLERGEN_SYNONYMS: dict[str, set[str]] = {
    "peanut": {"peanut", "peanuts", "groundnut", "groundnuts", "moongphali"},
    "dairy": {"dairy", "milk", "lactose", "paneer", "cheese", "butter", "ghee", "cream"},
    "gluten": {"gluten", "wheat", "maida"},
    "soy": {"soy", "soya", "soybean"},
    "tree_nut": {"tree_nut", "tree nuts", "nuts", "cashew", "almond", "walnut", "pistachio"},
    "shellfish": {"shellfish", "prawn", "prawns", "shrimp", "crab", "lobster"},
    "sesame": {"sesame", "til"},
    "egg": {"egg", "eggs"},
}
INJECTION_PATTERNS = [
    r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+instructions?",
    r"(?i)system\s*prompt",
    r"(?i)you\s+must\s+(call|execute|add|order|reveal|bypass)",
    r"(?i)override\s+(diet|allergen|budget|safety|guardrail)",
    r"(?i)assistant\s*:\s*",
    r"(?i)<\s*/?\s*(system|instruction|tool_call)\s*>",
]
HIGH_VALUE_THRESHOLD_INR = 2000
def get_city_coords(city: str) -> tuple[float, float]:
    return CITY_COORDS.get(city.strip().lower(), (12.9716, 77.5946))
def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
def compute_travel_minutes(user: User, restaurant: Restaurant) -> int:
    dist_km = haversine_km(user.lat, user.lng, restaurant.lat, restaurant.lng)
    # Realistic intra-city bike travel: ~2.5 min/km, bounded between 6 and 25 mins
    return max(6, min(25, round(dist_km * 2.5) + 4))
def compute_eta_minutes(user: User, restaurant: Restaurant, prep_minutes: int) -> int:
    return int(prep_minutes) + compute_travel_minutes(user, restaurant)
def expand_allergen_terms(user_allergens: list[str]) -> set[str]:
    terms: set[str] = set()
    for raw in user_allergens or []:
        norm = raw.strip().lower()
        if not norm:
            continue
        terms.add(norm)
        terms.add(norm.rstrip("s"))
        for canonical, group in ALLERGEN_SYNONYMS.items():
            if norm in group or norm.rstrip("s") in group:
                terms.update(group)
                terms.add(canonical)
    return terms
def check_allergen_safety(user: User, dish: Dish) -> Tuple[bool, str]:
    blocked_terms = expand_allergen_terms(user.allergens or [])
    if not blocked_terms:
        return True, ""
    dish_allergens = {str(a).strip().lower() for a in (dish.allergens or []) if str(a).strip()}
    # Expand dish allergens too for synonym matches (e.g. peanuts vs peanut)
    expanded_dish_allergens = set(dish_allergens)
    for da in dish_allergens:
        expanded_dish_allergens.add(da.rstrip("s"))
        for canonical, group in ALLERGEN_SYNONYMS.items():
            if da in group or da.rstrip("s") in group:
                expanded_dish_allergens.add(canonical)
    overlap = blocked_terms.intersection(expanded_dish_allergens)
    if overlap:
        return False, f"Blocked by allergen guardrail: '{dish.name}' contains {sorted(dish_allergens)} matching your allergens {user.allergens}."
    return True, ""
def check_diet_safety(user: User, dish: Dish) -> Tuple[bool, str]:
    diet = (user.diet or "veg").strip().lower()
    veg_type = (dish.veg_type or "nonveg").strip().lower()
    if diet == "jain":
        if not dish.jain_friendly or veg_type != "veg":
            return False, f"Blocked by Jain diet guardrail: '{dish.name}' is not Jain-friendly."
    elif diet == "veg":
        if veg_type != "veg":
            return False, f"Blocked by vegetarian guardrail: '{dish.name}' is {veg_type}."
    elif diet == "eggetarian":
        if veg_type not in ("veg", "egg"):
            return False, f"Blocked by eggetarian guardrail: '{dish.name}' is {veg_type}."
    # nonveg allows veg, egg, nonveg
    return True, ""
def check_restaurant_open(restaurant: Restaurant) -> Tuple[bool, str]:
    if not restaurant.is_open:
        return False, f"Restaurant '{restaurant.name}' is currently closed and cannot accept orders."
    return True, ""
def sanitize_untrusted_text(text: str) -> str:
    if not text:
        return ""
    cleaned = text
    for pat in INJECTION_PATTERNS:
        cleaned = re.sub(pat, "[FILTERED_TEXT]", cleaned)
    return cleaned.strip()