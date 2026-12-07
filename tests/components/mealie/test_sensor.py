"""Tests for the Mealie sensors."""

import asyncio
from unittest.mock import AsyncMock, patch

from aiomatpriskollen import MatpriskollenConnectionError, Store
from freezegun.api import FrozenDateTimeFactory
import pytest
from syrupy.assertion import SnapshotAssertion

from homeassistant.components.mealie.coordinator import PROMOTIONS_UPDATE_INTERVAL
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from . import setup_integration

from tests.common import MockConfigEntry, async_fire_time_changed, snapshot_platform

RECOMMENDED_RECIPE = "sensor.mealie_recommended_recipe_1"
SACHER_TORTE = "Original Sacher-Torte (2)"


@pytest.mark.usefixtures("mock_matpriskollen", "mock_promotions_client")
async def test_entities(
    hass: HomeAssistant,
    snapshot: SnapshotAssertion,
    entity_registry: er.EntityRegistry,
    promotions_config_entry: MockConfigEntry,
) -> None:
    """Test the sensor entities."""
    with patch("homeassistant.components.mealie.PLATFORMS", [Platform.SENSOR]):
        await setup_integration(hass, promotions_config_entry)
        await hass.async_block_till_done(wait_background_tasks=True)

    await snapshot_platform(
        hass, entity_registry, snapshot, promotions_config_entry.entry_id
    )


@pytest.mark.usefixtures("mock_matpriskollen", "mock_promotions_client")
async def test_recommended_recipe_shows_promoted_ingredients(
    hass: HomeAssistant, promotions_config_entry: MockConfigEntry
) -> None:
    """Test US-02 AC1: a recommended recipe shows its ingredients on promotion."""
    await setup_integration(hass, promotions_config_entry)
    await hass.async_block_till_done(wait_background_tasks=True)

    state = hass.states.get(RECOMMENDED_RECIPE)
    assert state
    assert state.state == SACHER_TORTE
    assert state.attributes["promoted_ingredients"] == ["dark chocolate", "butter"]
    assert [
        (offer["ingredient"], offer["store"], offer["price"])
        for offer in state.attributes["offers"]
    ] == [
        ("dark chocolate", "ICA Nära Testgatan", "25,00/frp"),
        ("dark chocolate", "Willys Testplan", "25,00/frp"),
        ("butter", "ICA Nära Testgatan", "2 för 89,00"),
        ("butter", "Willys Testplan", "2 för 89,00"),
    ]


@pytest.mark.usefixtures("mock_promotions_client")
async def test_recommendations_unknown_while_loading(
    hass: HomeAssistant,
    mock_matpriskollen: AsyncMock,
    promotions_config_entry: MockConfigEntry,
) -> None:
    """Test the recommendations are unknown until the first promotions refresh."""
    stores = mock_matpriskollen.get_stores_from_postal_code.return_value
    loaded = asyncio.Event()

    async def _get_stores(postal_code: str) -> list[Store]:
        await loaded.wait()
        return stores

    mock_matpriskollen.get_stores_from_postal_code.side_effect = _get_stores

    await setup_integration(hass, promotions_config_entry)

    assert hass.states.get(RECOMMENDED_RECIPE).state == STATE_UNKNOWN

    loaded.set()
    await hass.async_block_till_done(wait_background_tasks=True)

    assert hass.states.get(RECOMMENDED_RECIPE).state == SACHER_TORTE


@pytest.mark.usefixtures("mock_promotions_client")
async def test_recommendations_kept_during_outage(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_matpriskollen: AsyncMock,
    promotions_config_entry: MockConfigEntry,
) -> None:
    """Test QS2: recommendations keep showing while promotions cannot be refreshed."""
    await setup_integration(hass, promotions_config_entry)
    await hass.async_block_till_done(wait_background_tasks=True)

    mock_matpriskollen.get_stores_from_postal_code.side_effect = (
        MatpriskollenConnectionError
    )
    freezer.tick(PROMOTIONS_UPDATE_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    # The daily refresh ran and failed
    assert mock_matpriskollen.get_stores_from_postal_code.call_count == 2
    assert hass.states.get(RECOMMENDED_RECIPE).state == SACHER_TORTE


@pytest.mark.usefixtures("mock_promotions_client")
async def test_recommendations_unavailable_without_data(
    hass: HomeAssistant,
    mock_matpriskollen: AsyncMock,
    promotions_config_entry: MockConfigEntry,
) -> None:
    """Test the recommendations are unavailable when promotions were never fetched."""
    mock_matpriskollen.get_stores_from_postal_code.side_effect = (
        MatpriskollenConnectionError
    )

    await setup_integration(hass, promotions_config_entry)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert hass.states.get(RECOMMENDED_RECIPE).state == STATE_UNAVAILABLE


@pytest.mark.usefixtures("mock_mealie_client")
async def test_no_recommended_recipes_without_postal_code(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test no recipes are recommended when grocery promotions are turned off."""
    await setup_integration(hass, mock_config_entry)

    assert hass.states.get(RECOMMENDED_RECIPE) is None
