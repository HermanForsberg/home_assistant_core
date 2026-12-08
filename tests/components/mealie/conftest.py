"""Mealie tests configuration."""

from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, patch

from aiomatpriskollen import Offer, Store
from aiomealie import (
    About,
    Mealplan,
    MealplanResponse,
    Recipe,
    RecipesResponse,
    ShoppingItemsResponse,
    ShoppingListsResponse,
    Statistics,
    UserInfo,
)
from mashumaro.codecs.orjson import ORJSONDecoder
import orjson
import pytest

from homeassistant.components.mealie.const import CONF_POSTAL_CODE, DOMAIN
from homeassistant.const import CONF_API_TOKEN, CONF_HOST

from tests.common import MockConfigEntry, load_fixture

SHOPPING_LIST_ID = "list-id-1"
SHOPPING_ITEM_NOTE = "Shopping Item 1"

CHOCOLATE = {"id": "chocolate-id", "name": "dark chocolate"}
BUTTER = {"id": "butter-id", "name": "butter"}
# Foods Mealie's parser finds in the fixture offers and Sacher-Torte ingredients
PARSED_FOODS = {
    "Choklad mörk": CHOCOLATE,
    "130g dark couverture chocolate (min. 55% cocoa content)": CHOCOLATE,
    "150g dark couverture chocolate (min. 55% cocoa content)": CHOCOLATE,
    "Smör, normalsaltat": BUTTER,
    "150g softened butter": BUTTER,
}


def _parse_ingredients(uri: str, data: dict[str, Any]) -> str:
    """Answer like Mealie's ingredient parser endpoint."""
    return orjson.dumps(
        [
            {
                "ingredient": {"food": PARSED_FOODS.get(text)},
                "confidence": {"food": 0.9},
            }
            for text in data["ingredients"]
        ]
    ).decode()


@pytest.fixture
def mock_setup_entry() -> Generator[AsyncMock]:
    """Override async_setup_entry."""
    with patch(
        "homeassistant.components.mealie.async_setup_entry",
        return_value=True,
    ) as mock_setup_entry:
        yield mock_setup_entry


@pytest.fixture
def mock_mealie_client() -> Generator[AsyncMock]:
    """Mock a Mealie client."""
    with (
        patch(
            "homeassistant.components.mealie.MealieClient",
            autospec=True,
        ) as mock_client,
        patch(
            "homeassistant.components.mealie.config_flow.MealieClient",
            new=mock_client,
        ),
    ):
        client = mock_client.return_value
        client.get_mealplans.return_value = MealplanResponse.from_json(
            load_fixture("get_mealplans.json", DOMAIN)
        )
        client.get_mealplan_today.return_value = ORJSONDecoder(list[Mealplan]).decode(
            load_fixture("get_mealplan_today.json", DOMAIN)
        )
        client.get_user_info.return_value = UserInfo.from_json(
            load_fixture("users_self.json", DOMAIN)
        )
        client.get_about.return_value = About.from_json(
            load_fixture("about.json", DOMAIN)
        )
        recipe = Recipe.from_json(load_fixture("get_recipe.json", DOMAIN))
        client.get_recipe.return_value = recipe
        recipes = RecipesResponse.from_json(load_fixture("get_recipes.json", DOMAIN))
        client.get_recipes.return_value = recipes
        client.import_recipe.return_value = recipe
        client.get_shopping_lists.return_value = ShoppingListsResponse.from_json(
            load_fixture("get_shopping_lists.json", DOMAIN)
        )
        client.get_shopping_items.return_value = ShoppingItemsResponse.from_json(
            load_fixture("get_shopping_items.json", DOMAIN)
        )
        client.get_statistics.return_value = Statistics.from_json(
            load_fixture("statistics.json", DOMAIN)
        )
        mealplan = Mealplan.from_json(load_fixture("mealplan.json", DOMAIN))
        client.random_mealplan.return_value = mealplan
        client.set_mealplan.return_value = mealplan
        client.update_mealplan.return_value = mealplan
        client.delete_mealplan.return_value = mealplan
        yield client


@pytest.fixture
def mock_promotions_client(mock_mealie_client: AsyncMock) -> AsyncMock:
    """Mock a Mealie client with one recipe and the ingredient parser."""
    mock_mealie_client.get_recipes.return_value = RecipesResponse(
        items=mock_mealie_client.get_recipes.return_value.items[:1]
    )
    mock_mealie_client._post.side_effect = _parse_ingredients
    return mock_mealie_client


@pytest.fixture
def mock_matpriskollen() -> Generator[AsyncMock]:
    """Mock a Matpriskollen client."""
    with patch(
        "homeassistant.components.mealie.Matpriskollen", autospec=True
    ) as mock_client:
        client = mock_client.return_value
        client.get_stores_from_postal_code.return_value = ORJSONDecoder(
            list[Store]
        ).decode(load_fixture("matpriskollen_stores.json", DOMAIN))
        client.get_deals_from_store.return_value = [
            Offer.from_dict(offer)
            for offer in orjson.loads(
                load_fixture("matpriskollen_offers.json", DOMAIN)
            )["offers"]
        ]
        yield client


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """Mock a config entry."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Mealie",
        data={CONF_HOST: "demo.mealie.io", CONF_API_TOKEN: "token"},
        entry_id="01J0BC4QM2YBRP6H5G933CETT7",
        unique_id="bf1c62fe-4941-4332-9886-e54e88dbdba0",
    )


@pytest.fixture
def promotions_config_entry() -> MockConfigEntry:
    """Mock a config entry with grocery promotions turned on."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Mealie",
        data={CONF_HOST: "demo.mealie.io", CONF_API_TOKEN: "token"},
        options={CONF_POSTAL_CODE: "11122"},
        entry_id="01J0BC4QM2YBRP6H5G933CETT7",
        unique_id="bf1c62fe-4941-4332-9886-e54e88dbdba0",
    )
