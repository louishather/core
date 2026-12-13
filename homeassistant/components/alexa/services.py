"""The alexa.send_delete_report service.

Alexa never forgets a device just because discovery stops returning it: it shows the
device as unresponsive until a skill sends a DeleteReport for it. Core only does that
for Home Assistant Cloud, so this service lets the YAML (own skill) setup do it too.

Needs `client_id`, `client_secret` and `endpoint` in the `smart_home:` config, and the
skill must have been granted "Send Alexa Events" (disable and re-enable the skill in the
Alexa app after turning that permission on).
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
from .const import DATA_ALEXA_CONFIG, DOMAIN
from .entities import ENTITY_ADAPTERS
from .state_report import async_send_delete_message

_LOGGER = logging.getLogger(__name__)

SERVICE_SEND_DELETE_REPORT = "send_delete_report"
ATTR_ALL_UNEXPOSED = "all_unexposed"
ATTR_FORCE = "force"

# Alexa caps the endpoints in one report; stay well under it.
BATCH_SIZE = 100

SEND_DELETE_REPORT_SCHEMA = probatio.Schema(
    {
        probatio.Optional(ATTR_ENTITY_ID): cv.entity_ids,
        probatio.Optional(ATTR_ALL_UNEXPOSED, default=False): cv.boolean,
        probatio.Optional(ATTR_FORCE, default=False): cv.boolean,
    }
)


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the alexa.send_delete_report service."""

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
        to_delete = sorted(
            entity_id
            for entity_id in entity_ids - skipped
            if entity_id.split(".", 1)[0] in ENTITY_ADAPTERS
        )

        failures: list[str] = []
        for start in range(0, len(to_delete), BATCH_SIZE):
            batch = to_delete[start : start + BATCH_SIZE]
            response = await async_send_delete_message(hass, config, batch)
            if response.status != 202:
                failures.append(f"HTTP {response.status}: {await response.text()}")
                continue
            _LOGGER.debug("Sent DeleteReport for %d entities", len(batch))

        if failures:
            raise HomeAssistantError(
                f"Alexa refused a delete report: {'; '.join(failures)}"
            )

        return {"deleted": to_delete, "skipped_still_exposed": sorted(skipped)}

    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_SEND_DELETE_REPORT,
        send_delete_report,
        schema=SEND_DELETE_REPORT_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
