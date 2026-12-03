"""Tests for the Mealie coordinators."""

from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock

from aiomatpriskollen import MatpriskollenConnectionError
from aiomealie import (
    MealieAuthenticationError,
    MealieConnectionError,
    MealieError,
    RecipesResponse,
)
import orjson
import pytest

from homeassistant.components.mealie.const import CONF_POSTAL_CODE, DOMAIN
from homeassistant.components.mealie.coordinator import (
    PROMOTIONS_UPDATE_INTERVAL,
    MealiePromotionsCoordinator,
)
from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.const import CONF_API_TOKEN, CONF_HOST, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import UpdateFailed
from homeassistant.util import dt as dt_util

from . import setup_integration

from tests.common import MockConfigEntry, async_fire_time_changed

RECIPES_SENSOR = "sensor.mealie_recipes"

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


@pytest.fixture
def mock_promotions_client(mock_mealie_client: AsyncMock) -> AsyncMock:
    """Mock a Mealie client with one recipe and the ingredient parser."""
    mock_mealie_client.get_recipes.return_value = RecipesResponse(
        items=mock_mealie_client.get_recipes.return_value.items[:1]
    )
    mock_mealie_client._post.side_effect = _parse_ingredients
    return mock_mealie_client


async def _setup_promotions(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> MealiePromotionsCoordinator:
    """Set up the integration and wait for the first promotions refresh."""
    await setup_integration(hass, config_entry)
    await hass.async_block_till_done(wait_background_tasks=True)
    coordinator = config_entry.runtime_data.promotions_coordinator
    assert coordinator is not None
    return coordinator


def test_promotions_update_interval() -> None:
    """Test promotions are refreshed once a day."""
    assert timedelta(days=1) == PROMOTIONS_UPDATE_INTERVAL


@pytest.mark.usefixtures("mock_matpriskollen", "mock_promotions_client")
async def test_promotions_recommend_recipes(
    hass: HomeAssistant, promotions_config_entry: MockConfigEntry
) -> None:
    """Test the coordinator recommends recipes from the nearby promotions."""
    coordinator = await _setup_promotions(hass, promotions_config_entry)

    assert coordinator.last_update_success
    assert coordinator.data is not None
    assert [shop.store.name for shop in coordinator.data.stores] == [
        "ICA Nära Testgatan",
        "Willys Testplan",
    ]
    assert [
        (
            recommendation.recipe.name,
            [
                (
                    ingredient.food,
                    [store_offer.store.name for store_offer in ingredient.offers],
                )
                for ingredient in recommendation.ingredients
            ],
        )
        for recommendation in coordinator.data.recommendations
    ] == [
        (
            "Original Sacher-Torte (2)",
            [
                ("dark chocolate", ["ICA Nära Testgatan", "Willys Testplan"]),
                ("butter", ["ICA Nära Testgatan", "Willys Testplan"]),
            ],
        )
    ]


@pytest.mark.usefixtures("mock_promotions_client")
async def test_promotions_no_discounted_ingredients(
    hass: HomeAssistant,
    mock_matpriskollen: AsyncMock,
    promotions_config_entry: MockConfigEntry,
) -> None:
    """Test no recipes are recommended when no ingredients are discounted."""
    mock_matpriskollen.get_deals_from_store.return_value = [
        offer
        for offer in mock_matpriskollen.get_deals_from_store.return_value
        if offer.product_name == "Diskmedel"
    ]

    coordinator = await _setup_promotions(hass, promotions_config_entry)

    assert coordinator.last_update_success
    assert coordinator.data is not None
    assert coordinator.data.recommendations == []


@pytest.mark.usefixtures("mock_matpriskollen", "mock_mealie_client")
async def test_promotions_disabled_without_postal_code(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test no promotions coordinator is created without a postal code."""
    await setup_integration(hass, mock_config_entry)

    assert mock_config_entry.runtime_data.promotions_coordinator is None


@pytest.mark.usefixtures("mock_promotions_client")
async def test_promotions_outage_keeps_previous_data(
    hass: HomeAssistant,
    mock_matpriskollen: AsyncMock,
    promotions_config_entry: MockConfigEntry,
) -> None:
    """Test QS2: a Matpriskollen outage keeps the previous data and retries later."""
    coordinator = await _setup_promotions(hass, promotions_config_entry)
    previous_data = coordinator.data

    mock_matpriskollen.get_stores_from_postal_code.side_effect = (
        MatpriskollenConnectionError
    )
    async_fire_time_changed(hass, dt_util.utcnow() + PROMOTIONS_UPDATE_INTERVAL)
    await hass.async_block_till_done()

    assert not coordinator.last_update_success
    assert coordinator.data is previous_data
    assert hass.states.get(RECIPES_SENSOR).state != STATE_UNAVAILABLE

    mock_matpriskollen.get_stores_from_postal_code.side_effect = None
    async_fire_time_changed(hass, dt_util.utcnow() + 2 * PROMOTIONS_UPDATE_INTERVAL)
    await hass.async_block_till_done()

    assert coordinator.last_update_success


@pytest.mark.parametrize(
    ("method", "exception"),
    [
        pytest.param("get_recipes", MealieConnectionError, id="recipes_unreachable"),
        pytest.param("get_recipe", MealieError, id="recipe_error"),
        pytest.param("_post", MealieConnectionError, id="parser_unreachable"),
    ],
)
@pytest.mark.usefixtures("mock_matpriskollen")
async def test_promotions_mealie_failure(
    hass: HomeAssistant,
    mock_promotions_client: AsyncMock,
    promotions_config_entry: MockConfigEntry,
    method: str,
    exception: type[MealieError],
) -> None:
    """Test Mealie errors while recommending fail only the promotions update."""
    getattr(mock_promotions_client, method).side_effect = exception

    coordinator = await _setup_promotions(hass, promotions_config_entry)

    assert not coordinator.last_update_success
    assert isinstance(coordinator.last_exception, UpdateFailed)
    assert coordinator.last_exception.translation_key == (
        "update_failed_recommendations"
    )
    assert hass.states.get(RECIPES_SENSOR).state != STATE_UNAVAILABLE


@pytest.mark.usefixtures("mock_matpriskollen")
async def test_promotions_mealie_auth_failed(
    hass: HomeAssistant,
    mock_promotions_client: AsyncMock,
    promotions_config_entry: MockConfigEntry,
) -> None:
    """Test an invalid Mealie token while recommending starts reauthentication."""
    mock_promotions_client.get_recipes.side_effect = MealieAuthenticationError

    coordinator = await _setup_promotions(hass, promotions_config_entry)

    assert not coordinator.last_update_success
    assert [
        flow["context"]["source"] for flow in hass.config_entries.flow.async_progress()
    ] == [SOURCE_REAUTH]
