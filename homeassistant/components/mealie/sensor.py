"""Support for Mealie sensors."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, override

from aiomealie import Statistics

from homeassistant.components.sensor import (
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from .coordinator import (
    MealieConfigEntry,
    MealiePromotionsCoordinator,
    MealieStatisticsCoordinator,
)
from .entity import MealieEntity
from .promotions import RecipeRecommendation

PARALLEL_UPDATES = 0

RECOMMENDED_RECIPE_COUNT = 3
ATTR_PROMOTED_INGREDIENTS = "promoted_ingredients"
ATTR_OFFERS = "offers"


@dataclass(frozen=True, kw_only=True)
class MealieStatisticsSensorEntityDescription(SensorEntityDescription):
    """Describes Mealie Statistics sensor entity."""

    value_fn: Callable[[Statistics], StateType]


SENSOR_TYPES: tuple[MealieStatisticsSensorEntityDescription, ...] = (
    MealieStatisticsSensorEntityDescription(
        key="recipes",
        state_class=SensorStateClass.TOTAL,
        value_fn=lambda statistics: statistics.total_recipes,
    ),
    MealieStatisticsSensorEntityDescription(
        key="users",
        state_class=SensorStateClass.TOTAL,
        value_fn=lambda statistics: statistics.total_users,
    ),
    MealieStatisticsSensorEntityDescription(
        key="categories",
        state_class=SensorStateClass.TOTAL,
        value_fn=lambda statistics: statistics.total_categories,
    ),
    MealieStatisticsSensorEntityDescription(
        key="tags",
        state_class=SensorStateClass.TOTAL,
        value_fn=lambda statistics: statistics.total_tags,
    ),
    MealieStatisticsSensorEntityDescription(
        key="tools",
        state_class=SensorStateClass.TOTAL,
        value_fn=lambda statistics: statistics.total_tools,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MealieConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Mealie sensors based on a config entry."""
    coordinator = entry.runtime_data.statistics_coordinator

    async_add_entities(
        MealieStatisticSensors(coordinator, description) for description in SENSOR_TYPES
    )

    if (
        promotions_coordinator := entry.runtime_data.promotions_coordinator
    ) is not None:
        async_add_entities(
            MealieRecommendedRecipeSensor(promotions_coordinator, rank)
            for rank in range(1, RECOMMENDED_RECIPE_COUNT + 1)
        )


class MealieStatisticSensors(MealieEntity, SensorEntity):
    """Defines a Mealie sensor."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    entity_description: MealieStatisticsSensorEntityDescription
    coordinator: MealieStatisticsCoordinator

    def __init__(
        self,
        coordinator: MealieStatisticsCoordinator,
        description: MealieStatisticsSensorEntityDescription,
    ) -> None:
        """Initialize Mealie sensor."""
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._attr_translation_key = description.key

    @property
    @override
    def native_value(self) -> StateType:
        """Return the state of the sensor."""
        return self.entity_description.value_fn(self.coordinator.data)


class MealieRecommendedRecipeSensor(
    MealieEntity[MealiePromotionsCoordinator], SensorEntity
):
    """Defines a sensor for a recipe recommended from grocery promotions."""

    _attr_translation_key = "recommended_recipe"
    _unrecorded_attributes = frozenset({ATTR_OFFERS})

    def __init__(self, coordinator: MealiePromotionsCoordinator, rank: int) -> None:
        """Initialize the recommended recipe sensor."""
        super().__init__(coordinator, f"recommended_recipe_{rank}")
        self._index = rank - 1
        self._attr_translation_placeholders = {"rank": str(rank)}

    @property
    @override
    def available(self) -> bool:
        """Return if entity is available."""
        # Promotions only refresh daily, so keep the last results through an outage
        return super().available or self.coordinator.data is not None

    @property
    def _recommendation(self) -> RecipeRecommendation | None:
        """Return the recommendation at this sensor's rank."""
        if self.coordinator.data is None:
            return None
        recommendations = self.coordinator.data.recommendations
        if self._index >= len(recommendations):
            return None
        return recommendations[self._index]

    @property
    @override
    def native_value(self) -> str | None:
        """Return the name of the recommended recipe."""
        if (recommendation := self._recommendation) is None:
            return None
        return recommendation.recipe.name

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the ingredients on promotion and their offers."""
        if (recommendation := self._recommendation) is None:
            return None
        return {
            ATTR_PROMOTED_INGREDIENTS: [
                ingredient.food for ingredient in recommendation.ingredients
            ],
            ATTR_OFFERS: [
                {
                    "ingredient": ingredient.food,
                    "store": store_offer.store.name,
                    "product": store_offer.offer.product_name,
                    "description": store_offer.offer.description,
                    "price": store_offer.offer.price,
                    "regular_price": store_offer.offer.regular_price or None,
                    "requires_membership_card": (
                        store_offer.offer.requires_membership_card
                    ),
                    "valid_to": store_offer.offer.valid_to,
                }
                for ingredient in recommendation.ingredients
                for store_offer in ingredient.offers
            ],
        }
