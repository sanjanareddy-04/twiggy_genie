from app.models import Dish, User

KNOWN_ALLERGENS = {"dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"}
DIETS = {"veg", "nonveg", "jain", "eggetarian"}


def user_allergens(user: User) -> set[str]:
    return {value for value in user.allergens.split(";") if value}


def dish_allergens(dish: Dish) -> set[str]:
    return {value for value in dish.allergens.split(";") if value}


def dish_is_safe(
    dish: Dish,
    user: User,
    requested_allergens: set[str] | None = None,
    diet_override: str | None = None,
) -> bool:
    restricted = user_allergens(user) | (requested_allergens or set())
    if restricted - KNOWN_ALLERGENS or dish_allergens(dish) - KNOWN_ALLERGENS:
        return False
    if restricted & dish_allergens(dish):
        return False
    for diet in (user.diet, diet_override):
        if diet is None:
            continue
        if diet not in DIETS:
            return False
        if diet in {"veg", "jain"} and dish.veg_type != "veg":
            return False
        if diet == "eggetarian" and dish.veg_type == "nonveg":
            return False
        if diet == "jain" and not dish.jain_friendly:
            return False
    return True
