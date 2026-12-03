"""Recommend Mealie recipes based on grocery promotions."""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime

from aiomatpriskollen import Offer, Store
from aiomealie import Ingredient, Recipe

from .parser import ParsedFood


@dataclass
class StorePromotions:
    """Promotions offered by a single store."""

    store: Store
    offers: list[Offer]


@dataclass(frozen=True)
class StoreOffer:
    """An offer together with the store offering it."""

    store: Store
    offer: Offer


@dataclass(frozen=True)
class PromotedIngredient:
    """A recipe food that is on promotion, with its offers nearest store first."""

    food: str
    offers: list[StoreOffer]


@dataclass(frozen=True)
class RecipeRecommendation:
    """A recipe with the ingredients that are on promotion."""

    recipe: Recipe
    ingredients: list[PromotedIngredient]


@dataclass(frozen=True)
class _RecipeFood:
    name: str
    food_id: str | None
    names: frozenset[str]


def ingredient_text(ingredient: Ingredient) -> str | None:
    """Return the text to parse for an ingredient without a food."""
    return ingredient.original_text or ingredient.note or None


def texts_to_parse(
    recipes: Iterable[Recipe], promotions: Iterable[StorePromotions]
) -> list[str]:
    """Return the unique texts to send to Mealie's parser."""
    texts = {
        offer.product_name
        for store_promotions in promotions
        for offer in store_promotions.offers
    }
    texts.update(
        text
        for recipe in recipes
        for ingredient in recipe.ingredients
        if ingredient.food is None and (text := ingredient_text(ingredient))
    )
    return sorted(texts)


def recommend_recipes(
    recipes: Iterable[Recipe],
    promotions: Iterable[StorePromotions],
    parsed_foods: Mapping[str, ParsedFood],
    now: datetime,
) -> list[RecipeRecommendation]:
    """Recommend recipes with active promotions, most promoted ingredients first."""
    by_id: defaultdict[str, list[StoreOffer]] = defaultdict(list)
    by_name: defaultdict[str, list[StoreOffer]] = defaultdict(list)
    for store_promotions in promotions:
        for offer in store_promotions.offers:
            parsed = parsed_foods.get(offer.product_name)
            if parsed is None or not _is_active(offer, now):
                continue
            store_offer = StoreOffer(store_promotions.store, offer)
            if parsed.food_id:
                by_id[parsed.food_id].append(store_offer)
            if parsed.name:
                by_name[parsed.name.casefold()].append(store_offer)

    recommendations = []
    for recipe in recipes:
        promoted: dict[str, PromotedIngredient | None] = {}
        for ingredient in recipe.ingredients:
            food = _recipe_food(ingredient, parsed_foods)
            if (
                food is None
                or (key := food.food_id or food.name.casefold()) in promoted
            ):
                continue
            offers = _find_offers(food, by_id, by_name)
            promoted[key] = PromotedIngredient(food.name, offers) if offers else None
        ingredients = [ingredient for ingredient in promoted.values() if ingredient]
        if ingredients:
            recommendations.append(RecipeRecommendation(recipe, ingredients))
    return sorted(
        recommendations,
        key=lambda recommendation: (
            -len(recommendation.ingredients),
            recommendation.recipe.name.casefold(),
        ),
    )


def _recipe_food(
    ingredient: Ingredient, parsed_foods: Mapping[str, ParsedFood]
) -> _RecipeFood | None:
    """Return the food of an ingredient, parsing its text when it has none."""
    if (food := ingredient.food) is not None:
        names = [food.name, food.plural_name, *food.aliases]
        return _RecipeFood(
            food.name,
            food.food_id,
            frozenset(name.casefold() for name in names if name),
        )
    if (text := ingredient_text(ingredient)) is None:
        return None
    parsed = parsed_foods.get(text)
    if parsed is None or parsed.name is None:
        return None
    return _RecipeFood(parsed.name, parsed.food_id, frozenset({parsed.name.casefold()}))


def _find_offers(
    food: _RecipeFood,
    by_id: Mapping[str, list[StoreOffer]],
    by_name: Mapping[str, list[StoreOffer]],
) -> list[StoreOffer]:
    """Return the offers for a food, nearest store first."""
    found = list(by_id.get(food.food_id, [])) if food.food_id else []
    for name in food.names:
        found.extend(by_name.get(name, []))
    unique = {(match.store.uuid, match.offer.id): match for match in found}
    return sorted(unique.values(), key=lambda match: match.store.distance)


def _is_active(offer: Offer, now: datetime) -> bool:
    return (offer.valid_from is None or offer.valid_from <= now) and (
        offer.valid_to is None or offer.valid_to >= now
    )
