"""Sensoren für Mein Trakt."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import MediaList, TraktConfigEntry, TraktCoordinator, TraktData

LISTS = {
    "upcoming_episodes": "Folgen",
    "upcoming_movies": "Filme",
    "up_next": "Folgen",
    "movie_watchlist": "Filme",
}


@dataclass(frozen=True, kw_only=True)
class StatDescription(SensorEntityDescription):
    """Kennzahl aus der Trakt-Statistik."""

    value: Callable[[dict[str, Any]], int]


STATS = (
    StatDescription(
        key="movies_watched",
        native_unit_of_measurement="Filme",
        state_class=SensorStateClass.TOTAL,
        value=lambda stats: stats["movies"]["watched"],
    ),
    StatDescription(
        key="shows_watched",
        native_unit_of_measurement="Serien",
        state_class=SensorStateClass.TOTAL,
        value=lambda stats: stats["shows"]["watched"],
    ),
    StatDescription(
        key="episodes_watched",
        native_unit_of_measurement="Folgen",
        state_class=SensorStateClass.TOTAL,
        value=lambda stats: stats["episodes"]["watched"],
    ),
    StatDescription(
        key="watch_time",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_unit_of_measurement=UnitOfTime.HOURS,
        suggested_display_precision=0,
        value=lambda stats: stats["movies"]["minutes"] + stats["episodes"]["minutes"],
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TraktConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Sensoren anlegen."""
    coordinator = entry.runtime_data
    async_add_entities(
        [
            *(
                ListSensor(
                    coordinator,
                    SensorEntityDescription(key=key, native_unit_of_measurement=unit),
                )
                for key, unit in LISTS.items()
            ),
            *(StatSensor(coordinator, description) for description in STATS),
        ]
    )


class TraktSensor(CoordinatorEntity[TraktCoordinator], SensorEntity):
    """Gemeinsame Angaben."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: TraktCoordinator, description: SensorEntityDescription
    ) -> None:
        """Sensor dem Konto zuordnen."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self.entity_description = description
        self._attr_translation_key = description.key
        self._attr_unique_id = f"{entry.unique_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, str(entry.unique_id))},
            name="Trakt",
            manufacturer="Trakt",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url="https://app.trakt.tv",
        )

    @property
    def section(self) -> Any:
        """Der zugehörige Bereich des letzten Abrufs."""
        raise NotImplementedError

    @property
    def available(self) -> bool:
        """Nicht verfügbar, wenn Trakt den Bereich nicht freigibt."""
        return super().available and self.section is not None


class ListSensor(TraktSensor):
    """Anzahl als Zustand, Einträge im Attribut data."""

    _unrecorded_attributes = frozenset({"data"})

    @property
    def section(self) -> MediaList | None:
        """Liste dieses Sensors."""
        data: TraktData = self.coordinator.data
        return getattr(data, self.entity_description.key)

    @property
    def native_value(self) -> int | None:
        """Anzahl der Einträge."""
        return self.section.total if self.section else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Einträge im Format der Upcoming Media Card."""
        return {"data": self.section.entries} if self.section else None


class StatSensor(TraktSensor):
    """Kennzahl."""

    entity_description: StatDescription

    @property
    def section(self) -> dict[str, Any] | None:
        """Statistik."""
        return self.coordinator.data.stats

    @property
    def native_value(self) -> int | None:
        """Wert der Kennzahl."""
        return self.entity_description.value(self.section) if self.section else None
