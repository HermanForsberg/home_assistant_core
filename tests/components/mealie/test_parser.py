"""Tests for the Mealie ingredient parser adapter."""

from unittest.mock import AsyncMock, call

from aiomealie import (
    MealieAuthenticationError,
    MealieClient,
    MealieConnectionError,
    MealieError,
)
import orjson
import pytest

from homeassistant.components.mealie.const import DOMAIN
from homeassistant.components.mealie.parser import (
    PARSE_BATCH_SIZE,
    PARSER_URI,
    ParsedFood,
    async_parse_ingredients,
)
from homeassistant.core import HomeAssistant

from tests.common import async_load_fixture


@pytest.fixture
def client() -> AsyncMock:
    """Mock a Mealie client."""
    return AsyncMock(spec=MealieClient)


async def test_parse_ingredients(hass: HomeAssistant, client: AsyncMock) -> None:
    """Test matched, unmatched and missing foods are converted."""
    client._post.return_value = await async_load_fixture(
        hass, "parse_ingredients.json", DOMAIN
    )

    result = await async_parse_ingredients(
        client, ["Kycklingfilé", "Laxfilé", "Diskmedel"], parser="brute"
    )

    client._post.assert_awaited_once_with(
        PARSER_URI,
        {"parser": "brute", "ingredients": ["Kycklingfilé", "Laxfilé", "Diskmedel"]},
    )
    assert result == [
        ParsedFood(
            input="Kycklingfilé",
            food_id="a1b2c3d4-0000-4000-8000-000000000001",
            name="kycklingfilé",
            confidence=0.92,
        ),
        ParsedFood(input="Laxfilé", food_id=None, name="laxfilé", confidence=0.61),
        ParsedFood(input="Diskmedel", food_id=None, name=None, confidence=None),
    ]


async def test_parse_ingredients_batches(client: AsyncMock) -> None:
    """Test large inputs are split into batches."""
    texts = [f"food {i}" for i in range(PARSE_BATCH_SIZE + 1)]
    item = {"ingredient": {"food": None}, "confidence": {"food": None}}
    client._post.side_effect = [
        orjson.dumps([item] * PARSE_BATCH_SIZE).decode(),
        orjson.dumps([item]).decode(),
    ]

    result = await async_parse_ingredients(client, texts)

    assert client._post.await_args_list == [
        call(PARSER_URI, {"parser": "nlp", "ingredients": texts[:PARSE_BATCH_SIZE]}),
        call(PARSER_URI, {"parser": "nlp", "ingredients": texts[PARSE_BATCH_SIZE:]}),
    ]
    assert [parsed.input for parsed in result] == texts


async def test_parse_ingredients_empty(client: AsyncMock) -> None:
    """Test no request is made without texts."""
    assert await async_parse_ingredients(client, []) == []
    client._post.assert_not_awaited()


async def test_parse_ingredients_falls_back_to_single_texts(
    client: AsyncMock,
) -> None:
    """Test a failing batch is retried per text and unparsable texts are empty."""
    item = {
        "ingredient": {"food": {"id": "food-id", "name": "bacon"}},
        "confidence": {"food": 0.96},
    }
    client._post.side_effect = [
        MealieError,
        orjson.dumps([item]).decode(),
        MealieError,
    ]

    result = await async_parse_ingredients(
        client, ["Bacon, skivat, 3-p", "Glass Barattolino Pint"]
    )

    assert client._post.await_args_list == [
        call(
            PARSER_URI,
            {
                "parser": "nlp",
                "ingredients": ["Bacon, skivat, 3-p", "Glass Barattolino Pint"],
            },
        ),
        call(PARSER_URI, {"parser": "nlp", "ingredients": ["Bacon, skivat, 3-p"]}),
        call(PARSER_URI, {"parser": "nlp", "ingredients": ["Glass Barattolino Pint"]}),
    ]
    assert result == [
        ParsedFood(
            input="Bacon, skivat, 3-p",
            food_id="food-id",
            name="bacon",
            confidence=0.96,
        ),
        ParsedFood(
            input="Glass Barattolino Pint", food_id=None, name=None, confidence=None
        ),
    ]


async def test_parse_ingredients_retries_dropped_connection(
    client: AsyncMock,
) -> None:
    """Test a request is retried once when Mealie drops the connection."""
    item = {"ingredient": {"food": None}, "confidence": {"food": None}}
    client._post.side_effect = [MealieConnectionError, orjson.dumps([item]).decode()]

    result = await async_parse_ingredients(client, ["Glögg"])

    assert client._post.await_count == 2
    assert result == [
        ParsedFood(input="Glögg", food_id=None, name=None, confidence=None)
    ]


@pytest.mark.parametrize(
    "side_effect",
    [
        pytest.param(
            [MealieConnectionError, MealieConnectionError],
            id="batch_connection_error",
        ),
        pytest.param([MealieAuthenticationError], id="batch_auth_error"),
        pytest.param(
            [MealieError, MealieConnectionError, MealieConnectionError],
            id="single_connection_error",
        ),
        pytest.param([MealieError, MealieAuthenticationError], id="single_auth_error"),
    ],
)
async def test_parse_ingredients_error(
    client: AsyncMock, side_effect: list[type[MealieError]]
) -> None:
    """Test connection and authentication errors propagate to the caller."""
    client._post.side_effect = side_effect

    with pytest.raises(side_effect[-1]):
        await async_parse_ingredients(client, ["Kycklingfilé"])
