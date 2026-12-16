"""When Alexa discovered each entity, for the own-skill (YAML) setup.

Alexa keeps a device until a DeleteReport removes it, and doesn't say what it holds, so
this records every entity a Discover response returned. An entry is dropped once a
DeleteReport for it is accepted, so `first_discovered` counts from the last removal.
"""

from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN

STORAGE_KEY = f"{DOMAIN}.discovery_log"
STORAGE_VERSION = 1
SAVE_DELAY = 10


class AlexaDiscoveryLog:
    """Entity IDs Alexa has discovered, with first and last discovery times."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the log."""
        self._store: Store[dict[str, dict[str, str]]] = Store(
            hass, STORAGE_VERSION, STORAGE_KEY
        )
        self._entries: dict[str, dict[str, str]] = {}

    async def async_load(self) -> None:
        """Load the log from disk."""
        self._entries = await self._store.async_load() or {}

    @callback
    def async_discovered(self, entity_ids: list[str]) -> None:
        """Record a Discover response."""
        now = dt_util.utcnow().isoformat()
        for entity_id in entity_ids:
            entry = self._entries.setdefault(entity_id, {"first_discovered": now})
            entry["last_discovered"] = now
        self._store.async_delay_save(lambda: self._entries, SAVE_DELAY)

    @callback
    def async_deleted(self, entity_ids: list[str]) -> None:
        """Forget entities Alexa accepted a DeleteReport for."""
        for entity_id in entity_ids:
            self._entries.pop(entity_id, None)
        self._store.async_delay_save(lambda: self._entries, SAVE_DELAY)

    def __contains__(self, entity_id: str) -> bool:
        """Return whether Alexa has discovered the entity."""
        return entity_id in self._entries

    def first_discovered(self, entity_id: str) -> datetime | None:
        """Return when Alexa first discovered the entity, if it has."""
        if (entry := self._entries.get(entity_id)) is None:
            return None
        return dt_util.parse_datetime(entry["first_discovered"])

    def discovered_within(self, entity_id: str, period: timedelta) -> bool:
        """Return whether Alexa first discovered the entity within the period."""
        first = self.first_discovered(entity_id)
        return first is not None and dt_util.utcnow() - first <= period

    def as_list(self) -> list[dict[str, Any]]:
        """Return every entry, sorted by entity ID."""
        return [
            {"entity_id": entity_id, **entry}
            for entity_id, entry in sorted(self._entries.items())
        ]
