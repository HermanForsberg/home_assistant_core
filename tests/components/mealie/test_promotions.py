"""Tests for recommending Mealie recipes based on grocery promotions."""

from datetime import UTC, datetime
import time
from typing import Any

from aiomatpriskollen import Offer, Store
from aiomealie import Recipe
import pytest

from homeassistant.components.mealie.parser import ParsedFood
from homeassistant.components.mealie.promotions import (
    RecipeRecommendation,
    StorePromotions,
    recommend_recipes,
    texts_to_parse,
)

NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)
YESTERDAY = int(datetime(2026, 11, 30, tzinfo=UTC).timestamp())
NEXT_WEEK = int(datetime(2026, 12, 6, 23, tzinfo=UTC).timestamp())
TOMORROW = int(datetime(2026, 12, 2, tzinfo=UTC).timestamp())
LAST_WEEK = int(datetime(2026, 11, 24, tzinfo=UTC).timestamp())

NOTFARS_ID = "notfars-id"
LOK_ID = "lok-id"
TOMAT_ID = "tomat-id"
SMOR_ID = "smor-id"


def _store(store_id: int, name: str, distance: float) -> Store:
    return Store.from_dict(
        {
            "id": store_id,
            "name": name,
            "key": f"store-{store_id}",
            "chainName": name.split(maxsplit=1)[0],
            "offerCount": 0,
            "lat": 59.33,
            "lon": 18.05,
            "dist": distance,
        }
    )


def _offer(
    offer_id: int,
    product: str,
    valid_from: int = YESTERDAY,
    valid_to: int = NEXT_WEEK,
) -> Offer:
    return Offer.from_dict(
        {
            "id": offer_id,
            "description": "",
            "price": "10,00/frp",
            "comprice": "",
            "volume": "",
            "regular": "",
            "requiresMembershipCard": False,
            "product": {"name": product, "brand": None, "categories": []},
            "validFrom": valid_from,
            "validTo": valid_to,
        }
    )


def _food(food_id: str, name: str) -> dict[str, Any]:
    return {
        "id": food_id,
        "name": name,
        "description": "",
        "aliases": [],
        "createdAt": "2026-09-23T10:00:00",
        "updatedAt": "2026-09-23T10:00:00",
    }


def _ingredient(note: str, food: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "quantity": 1.0,
        "unit": None,
        "food": food,
        "note": note,
        "display": note,
        "title": None,
        "originalText": None,
        "referenceId": f"ref-{note}",
    }


def _recipe(name: str, ingredients: list[dict[str, Any]]) -> Recipe:
    return Recipe.from_dict(
        {
            "id": f"id-{name}",
            "userId": "user",
            "groupId": "group",
            "name": name,
            "slug": name.lower().replace(" ", "-"),
            "description": "",
            "recipeCategory": [],
            "tags": [],
            "tools": [],
            "recipeIngredient": ingredients,
            "recipeInstructions": [],
        }
    )


def _summary(
    recommendations: list[RecipeRecommendation],
) -> list[tuple[str, list[str]]]:
    return [
        (
            recommendation.recipe.name,
            [ingredient.food for ingredient in recommendation.ingredients],
        )
        for recommendation in recommendations
    ]


NEAR_STORE = _store(1, "ICA Nära", 0.4)
FAR_STORE = _store(2, "Willys Fridhemsplan", 1.3)

PROMOTIONS = [
    StorePromotions(
        FAR_STORE,
        [
            _offer(1, "Nötfärs, eko"),
            _offer(2, "Smör, normalsaltat"),
            _offer(3, "Laxfilé, fryst"),
        ],
    ),
    StorePromotions(
        NEAR_STORE,
        [
            _offer(4, "Nötfärs"),
            _offer(5, "Lök, gul"),
            _offer(6, "Krossade tomater"),
            _offer(7, "Diskmedel"),
        ],
    ),
]

PARSED_FOODS = {
    "Nötfärs, eko": ParsedFood("Nötfärs, eko", NOTFARS_ID, "Nötfärs", 0.99),
    "Nötfärs": ParsedFood("Nötfärs", NOTFARS_ID, "Nötfärs", 0.98),
    "Smör, normalsaltat": ParsedFood("Smör, normalsaltat", SMOR_ID, "Smör", 0.97),
    "Laxfilé, fryst": ParsedFood("Laxfilé, fryst", None, "laxfilé", 0.9),
    "Lök, gul": ParsedFood("Lök, gul", LOK_ID, "Lök", 0.95),
    "Krossade tomater": ParsedFood("Krossade tomater", TOMAT_ID, "Tomat", 0.9),
    "Diskmedel": ParsedFood("Diskmedel", None, None, None),
    "200 g laxfilé": ParsedFood("200 g laxfilé", None, "Laxfilé", 0.92),
}

BOLOGNESE = _recipe(
    "Klassisk bolognese",
    [
        _ingredient("800 g nötfärs", _food(NOTFARS_ID, "Nötfärs")),
        _ingredient("2 gula lökar", _food(LOK_ID, "Lök")),
        _ingredient("1 burk krossade tomater", _food(TOMAT_ID, "Tomat")),
        _ingredient("400 g pasta", _food("pasta-id", "Pasta")),
    ],
)
LAX_I_UGN = _recipe(
    "Lax i ugn",
    [
        _ingredient("200 g laxfilé"),
        _ingredient("25 g smör", _food(SMOR_ID, "Smör")),
    ],
)
PANCAKES = _recipe("Pancakes", [_ingredient("flour", _food("flour-id", "flour"))])


def test_recipe_with_more_promoted_ingredients_first() -> None:
    """Test US-03 AC1: three promoted ingredients rank above two."""
    recommendations = recommend_recipes(
        [LAX_I_UGN, PANCAKES, BOLOGNESE], PROMOTIONS, PARSED_FOODS, NOW
    )

    assert _summary(recommendations) == [
        ("Klassisk bolognese", ["Nötfärs", "Lök", "Tomat"]),
        ("Lax i ugn", ["Laxfilé", "Smör"]),
    ]


def test_tie_broken_by_recipe_name() -> None:
    """Test FR-06: recipes with as many promoted ingredients sort by name."""
    beef_stew = _recipe(
        "Biffgryta", [_ingredient("nötfärs", _food(NOTFARS_ID, "Nötfärs"))]
    )
    meat_sauce = _recipe(
        "köttfärssås", [_ingredient("nötfärs", _food(NOTFARS_ID, "Nötfärs"))]
    )

    recommendations = recommend_recipes(
        [meat_sauce, beef_stew], PROMOTIONS, PARSED_FOODS, NOW
    )

    assert [r.recipe.name for r in recommendations] == ["Biffgryta", "köttfärssås"]


@pytest.mark.parametrize(
    ("recipes", "promotions"),
    [
        pytest.param([PANCAKES], PROMOTIONS, id="no_matching_food"),
        pytest.param([BOLOGNESE], [], id="no_promotions"),
        pytest.param([], PROMOTIONS, id="no_recipes"),
    ],
)
def test_no_matching_recipes_returns_empty_list(
    recipes: list[Recipe], promotions: list[StorePromotions]
) -> None:
    """Test US-03 AC2: no promoted ingredients gives an empty list."""
    assert recommend_recipes(recipes, promotions, PARSED_FOODS, NOW) == []


@pytest.mark.parametrize(
    ("valid_from", "valid_to"),
    [
        pytest.param(TOMORROW, NEXT_WEEK, id="not_started"),
        pytest.param(LAST_WEEK, YESTERDAY, id="ended"),
    ],
)
def test_inactive_offers_ignored(valid_from: int, valid_to: int) -> None:
    """Test FR-05: only offers active now are used."""
    promotions = [
        StorePromotions(NEAR_STORE, [_offer(1, "Nötfärs", valid_from, valid_to)])
    ]

    assert recommend_recipes([BOLOGNESE], promotions, PARSED_FOODS, NOW) == []


def test_promoted_ingredients_list_store_offers() -> None:
    """Test US-02 AC1, FR-04 and NFR-04: every offer is shown with its store."""
    (bolognese,) = recommend_recipes([BOLOGNESE], PROMOTIONS, PARSED_FOODS, NOW)

    assert [
        (
            ingredient.food,
            [
                (store_offer.store.name, store_offer.offer.product_name)
                for store_offer in ingredient.offers
            ],
        )
        for ingredient in bolognese.ingredients
    ] == [
        (
            "Nötfärs",
            [("ICA Nära", "Nötfärs"), ("Willys Fridhemsplan", "Nötfärs, eko")],
        ),
        ("Lök", [("ICA Nära", "Lök, gul")]),
        ("Tomat", [("ICA Nära", "Krossade tomater")]),
    ]


def test_match_by_food_id() -> None:
    """Test foods linked to the same Mealie food match despite other names."""
    recipe = _recipe(
        "Chili", [_ingredient("ground beef", _food(NOTFARS_ID, "ground beef"))]
    )

    assert _summary(recommend_recipes([recipe], PROMOTIONS, PARSED_FOODS, NOW)) == [
        ("Chili", ["ground beef"])
    ]


def test_match_by_parsed_name() -> None:
    """Test foods outside Mealie's database match on the parsed name."""
    recipe = _recipe("Laxsallad", [_ingredient("200 g laxfilé")])

    assert _summary(recommend_recipes([recipe], PROMOTIONS, PARSED_FOODS, NOW)) == [
        ("Laxsallad", ["Laxfilé"])
    ]


def test_same_food_counted_once() -> None:
    """Test a food used twice in a recipe counts as one promoted ingredient."""
    recipe = _recipe(
        "Köttbullar",
        [
            _ingredient("250 g nötfärs", _food(NOTFARS_ID, "Nötfärs")),
            _ingredient("250 g nötfärs till såsen", _food(NOTFARS_ID, "Nötfärs")),
        ],
    )

    assert _summary(recommend_recipes([recipe], PROMOTIONS, PARSED_FOODS, NOW)) == [
        ("Köttbullar", ["Nötfärs"])
    ]


def test_texts_to_parse() -> None:
    """Test offer names and ingredients without food are collected once."""
    assert texts_to_parse([BOLOGNESE, LAX_I_UGN], PROMOTIONS) == [
        "200 g laxfilé",
        "Diskmedel",
        "Krossade tomater",
        "Laxfilé, fryst",
        "Lök, gul",
        "Nötfärs",
        "Nötfärs, eko",
        "Smör, normalsaltat",
    ]


def test_performance_100_recipes_200_offers() -> None:
    """Test NFR-05: ranking 100 recipes against 200 offers takes under 2 seconds."""
    offers = [_offer(i, f"Vara {i}") for i in range(200)]
    parsed_foods = {
        f"Vara {i}": ParsedFood(f"Vara {i}", f"food-{i}", f"vara {i}", 0.9)
        for i in range(200)
    }
    recipes = [
        _recipe(
            f"Recept {r}",
            [
                _ingredient(f"vara {i}", _food(f"food-{i}", f"Vara {i}"))
                for i in range(r % 20, 200, 20)
            ],
        )
        for r in range(100)
    ]

    start = time.perf_counter()
    recommendations = recommend_recipes(
        recipes, [StorePromotions(NEAR_STORE, offers)], parsed_foods, NOW
    )
    elapsed = time.perf_counter() - start

    assert len(recommendations) == 100
    assert elapsed < 2
