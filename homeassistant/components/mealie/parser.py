"""Adapter for Mealie's ingredient parser."""

from dataclasses import dataclass
from typing import Any, Literal

from aiomealie import (
    MealieAuthenticationError,
    MealieClient,
    MealieConnectionError,
    MealieError,
)
import orjson

from .const import LOGGER

PARSE_BATCH_SIZE = 100
PARSER_URI = "api/parser/ingredients"

type IngredientParser = Literal["nlp", "brute", "openai"]


@dataclass(frozen=True)
class ParsedFood:
    """Food that Mealie's parser found in an ingredient text."""

    input: str
    food_id: str | None
    """None when the food is not in Mealie's food database."""
    name: str | None
    confidence: float | None


async def async_parse_ingredients(
    client: MealieClient,
    texts: list[str],
    parser: IngredientParser = "nlp",
) -> list[ParsedFood]:
    """Parse ingredient texts with Mealie, returning one result per text."""
    results: list[ParsedFood] = []
    for start in range(0, len(texts), PARSE_BATCH_SIZE):
        batch = texts[start : start + PARSE_BATCH_SIZE]
        try:
            results.extend(await _async_parse_batch(client, batch, parser))
        except MealieAuthenticationError, MealieConnectionError:
            raise
        except MealieError:
            # Mealie fails the whole request when it cannot parse a single text
            results.extend(
                [await _async_parse_single(client, text, parser) for text in batch]
            )
    return results


async def _async_parse_single(
    client: MealieClient, text: str, parser: IngredientParser
) -> ParsedFood:
    """Parse one text, returning an empty result if Mealie cannot parse it."""
    try:
        (parsed,) = await _async_parse_batch(client, [text], parser)
    except MealieAuthenticationError, MealieConnectionError:
        raise
    except MealieError as error:
        LOGGER.debug("Mealie could not parse %s: %s", text, error)
        return ParsedFood(input=text, food_id=None, name=None, confidence=None)
    return parsed


async def _async_parse_batch(
    client: MealieClient, texts: list[str], parser: IngredientParser
) -> list[ParsedFood]:
    """Send texts to Mealie's parser in a single request."""
    data = {"parser": parser, "ingredients": texts}
    # aiomealie has no parser method, its request helper keeps auth and error mapping
    try:
        response = await client._post(PARSER_URI, data)  # noqa: SLF001
    except MealieConnectionError:
        # Mealie drops the kept-alive connection after a parser error
        response = await client._post(PARSER_URI, data)  # noqa: SLF001
    return [
        _to_parsed_food(text, item)
        for text, item in zip(texts, orjson.loads(response), strict=True)
    ]


def _to_parsed_food(text: str, item: dict[str, Any]) -> ParsedFood:
    """Convert one parser response item."""
    food = item["ingredient"]["food"] or {}
    return ParsedFood(
        input=text,
        food_id=food.get("id"),
        name=food.get("name"),
        confidence=item["confidence"]["food"],
    )
