"""The alexa.send_delete_report service.

Alexa never forgets a device just because discovery stops returning it: it shows the
device as unresponsive until a skill sends a DeleteReport for it. Core only does that
for Home Assistant Cloud, so this service lets the YAML (own skill) setup do it too.

Needs `client_id`, `client_secret` and `endpoint` in the `smart_home:` config, and the
skill must have been granted "Send Alexa Events" (disable and re-enable the skill in the
Alexa app after turning that permission on).

alexa.list_discovered returns what the discovery log holds, so a dashboard can list
entities Alexa still has but that are no longer exposed, and how long it has had them.
"""

import logging
from typing import Any

import probatio

from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service

from .config import AbstractConfig
from .const import DATA_ALEXA_CONFIG, DATA_ALEXA_DISCOVERY_LOG, DOMAIN
from .discovery_log import AlexaDiscoveryLog
from .entities import ENTITY_ADAPTERS
from .state_report import async_send_delete_message

_LOGGER = logging.getLogger(__name__)

SERVICE_SEND_DELETE_REPORT = "send_delete_report"
SERVICE_LIST_DISCOVERED = "list_discovered"
ATTR_ALL_UNEXPOSED = "all_unexposed"
ATTR_FORCE = "force"
ATTR_DISCOVERED_ONLY = "discovered_only"
ATTR_DISCOVERED_WITHIN = "discovered_within"
ATTR_UNEXPOSED_ONLY = "unexposed_only"

# Alexa caps the endpoints in one report; stay well under it.
BATCH_SIZE = 100

SEND_DELETE_REPORT_SCHEMA = probatio.Schema(
    {
        probatio.Optional(ATTR_ENTITY_ID): cv.entity_ids,
        probatio.Optional(ATTR_ALL_UNEXPOSED, default=False): cv.boolean,
        probatio.Optional(ATTR_FORCE, default=False): cv.boolean,
        probatio.Optional(ATTR_DISCOVERED_ONLY, default=False): cv.boolean,
        probatio.Optional(ATTR_DISCOVERED_WITHIN): cv.positive_time_period,
    }
)

LIST_DISCOVERED_SCHEMA = probatio.Schema(
    {probatio.Optional(ATTR_UNEXPOSED_ONLY, default=False): cv.boolean}
)


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the alexa.send_delete_report and alexa.list_discovered services."""

    async def send_delete_report(call: ServiceCall) -> dict[str, Any]:
        """Tell Alexa to forget entities it was told about earlier."""
        config: AbstractConfig = hass.data[DATA_ALEXA_CONFIG]
        if not config.supports_auth or config.endpoint is None:
            raise ServiceValidationError(
                "Sending delete reports needs client_id, client_secret and endpoint "
                "under alexa: smart_home:"
            )
        if not config.authorized:
            raise ServiceValidationError(
                "Alexa hasn't granted this skill permission to send events yet. Turn on "
                "'Send Alexa Events' for the skill, then disable and re-enable the "
                "skill in the Alexa app"
            )

        entity_ids: set[str] = set(call.data.get(ATTR_ENTITY_ID, []))
        if call.data[ATTR_ALL_UNEXPOSED]:
            entity_ids.update(
                state.entity_id
                for state in hass.states.async_all()
                if state.domain in ENTITY_ADAPTERS
            )
        if not entity_ids:
            raise ServiceValidationError(
                f"Give {ATTR_ENTITY_ID} or set {ATTR_ALL_UNEXPOSED}"
            )

        # Deleting something still exposed only hides it until the next discovery.
        skipped = (
            set()
            if call.data[ATTR_FORCE]
            else {
                entity_id for entity_id in entity_ids if config.should_expose(entity_id)
            }
        )
        candidates = {
            entity_id
            for entity_id in entity_ids - skipped
            if entity_id.split(".", 1)[0] in ENTITY_ADAPTERS
        }
        discovery_log: AlexaDiscoveryLog = hass.data[DATA_ALEXA_DISCOVERY_LOG]
        not_discovered: set[str] = set()
        too_old: set[str] = set()
        if call.data[ATTR_DISCOVERED_ONLY] or ATTR_DISCOVERED_WITHIN in call.data:
            not_discovered = {e for e in candidates if e not in discovery_log}
        if (period := call.data.get(ATTR_DISCOVERED_WITHIN)) is not None:
            too_old = {
                e
                for e in candidates - not_discovered
                if not discovery_log.discovered_within(e, period)
            }
        to_delete = sorted(candidates - not_discovered - too_old)

        failures: list[str] = []
        for start in range(0, len(to_delete), BATCH_SIZE):
            batch = to_delete[start : start + BATCH_SIZE]
            response = await async_send_delete_message(hass, config, batch)
            if response.status != 202:
                failures.append(f"HTTP {response.status}: {await response.text()}")
                continue
            discovery_log.async_deleted(batch)
            _LOGGER.debug("Sent DeleteReport for %d entities", len(batch))

        if failures:
            raise HomeAssistantError(
                f"Alexa refused a delete report: {'; '.join(failures)}"
            )

        return {
            "deleted": to_delete,
            "skipped_still_exposed": sorted(skipped),
            "skipped_not_discovered": sorted(not_discovered),
            "skipped_discovered_earlier": sorted(too_old),
        }

    async def list_discovered(call: ServiceCall) -> dict[str, Any]:
        """Return the entities Alexa has discovered, and whether each is exposed."""
        config: AbstractConfig = hass.data[DATA_ALEXA_CONFIG]
        discovery_log: AlexaDiscoveryLog = hass.data[DATA_ALEXA_DISCOVERY_LOG]
        entries = [
            {**entry, "exposed": config.should_expose(entry["entity_id"])}
            for entry in discovery_log.as_list()
        ]
        if call.data[ATTR_UNEXPOSED_ONLY]:
            entries = [entry for entry in entries if not entry["exposed"]]
        return {"entities": entries}

    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_SEND_DELETE_REPORT,
        send_delete_report,
        schema=SEND_DELETE_REPORT_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_LIST_DISCOVERED,
        list_discovered,
        schema=LIST_DISCOVERED_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
