"""Test the alexa.send_delete_report service."""

import pytest
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from homeassistant.components.alexa.const import (
    CONF_FILTER,
    DATA_ALEXA_CONFIG,
    DATA_ALEXA_DISCOVERY_LOG,
    DOMAIN,
)
from homeassistant.components.alexa.discovery_log import AlexaDiscoveryLog
from homeassistant.components.alexa.services import (
    ATTR_ALL_UNEXPOSED,
    ATTR_FORCE,
    SERVICE_SEND_DELETE_REPORT,
    async_setup_services,
)
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entityfilter

from .test_common import TEST_URL, MockConfig

EXPOSED = "light.exposed"
GONE = "light.gone"
OLD_SWITCH = "switch.old"


@pytest.fixture
def config(hass: HomeAssistant) -> MockConfig:
    """Return an authorized config exposing only light.exposed, with the service set up."""
    config = MockConfig(hass)
    config._config[CONF_FILTER] = entityfilter.FILTER_SCHEMA(
        {"include_entities": [EXPOSED]}
    )
    config._store.authorized = True
    hass.data[DATA_ALEXA_CONFIG] = config
    hass.data[DATA_ALEXA_DISCOVERY_LOG] = AlexaDiscoveryLog(hass)
    async_setup_services(hass)
    return config


NOTHING_SKIPPED_BY_LOG = {
    "skipped_not_discovered": [],
    "skipped_discovered_earlier": [],
}


async def _send(hass: HomeAssistant, **data: object) -> dict:
    """Call the service and return its response."""
    return await hass.services.async_call(
        DOMAIN,
        SERVICE_SEND_DELETE_REPORT,
        data,
        blocking=True,
        return_response=True,
    )


@pytest.mark.usefixtures("config")
async def test_deletes_unexposed_and_skips_exposed(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Exposed entities are left alone and the rest are reported deleted."""
    aioclient_mock.post(TEST_URL, text="", status=202)

    response = await _send(hass, **{ATTR_ENTITY_ID: [EXPOSED, GONE]})

    assert response == {
        "deleted": [GONE],
        "skipped_still_exposed": [EXPOSED],
        **NOTHING_SKIPPED_BY_LOG,
    }
    assert len(aioclient_mock.mock_calls) == 1
    payload = aioclient_mock.mock_calls[0][2]["event"]["payload"]
    assert payload["endpoints"] == [{"endpointId": "light#gone"}]


@pytest.mark.usefixtures("config")
async def test_force_deletes_exposed(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Force also reports entities that are still exposed."""
    aioclient_mock.post(TEST_URL, text="", status=202)

    response = await _send(hass, **{ATTR_ENTITY_ID: [EXPOSED, GONE], ATTR_FORCE: True})

    assert response == {
        "deleted": [EXPOSED, GONE],
        "skipped_still_exposed": [],
        **NOTHING_SKIPPED_BY_LOG,
    }


@pytest.mark.usefixtures("config")
async def test_all_unexposed(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """All unexposed covers every supported entity that isn't exposed."""
    aioclient_mock.post(TEST_URL, text="", status=202)
    for entity_id in (EXPOSED, GONE, OLD_SWITCH, "zwave.unsupported"):
        hass.states.async_set(entity_id, "on")

    response = await _send(hass, **{ATTR_ALL_UNEXPOSED: True})

    assert response == {
        "deleted": [GONE, OLD_SWITCH],
        "skipped_still_exposed": [EXPOSED],
        **NOTHING_SKIPPED_BY_LOG,
    }


@pytest.mark.usefixtures("config")
async def test_sends_in_batches(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Long lists are split over several reports."""
    aioclient_mock.post(TEST_URL, text="", status=202)
    entity_ids = [f"light.old_{number}" for number in range(250)]

    await _send(hass, **{ATTR_ENTITY_ID: entity_ids})

    assert len(aioclient_mock.mock_calls) == 3


@pytest.mark.usefixtures("config")
async def test_gateway_refusal(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A refusal from the event gateway is raised."""
    aioclient_mock.post(TEST_URL, text="bad token", status=403)

    with pytest.raises(HomeAssistantError, match="HTTP 403: bad token"):
        await _send(hass, **{ATTR_ENTITY_ID: [GONE]})


@pytest.mark.usefixtures("config")
async def test_needs_entities(hass: HomeAssistant) -> None:
    """Entity IDs or all_unexposed are required."""
    with pytest.raises(ServiceValidationError, match=ATTR_ALL_UNEXPOSED):
        await _send(hass)


async def test_needs_authorization(hass: HomeAssistant, config: MockConfig) -> None:
    """The skill must have granted permission to send events."""
    config._store.authorized = False

    with pytest.raises(ServiceValidationError, match="Send Alexa Events"):
        await _send(hass, **{ATTR_ENTITY_ID: [GONE]})


async def test_needs_credentials(hass: HomeAssistant) -> None:
    """Without client_id and client_secret the service explains what's missing."""

    class NoAuthConfig(MockConfig):
        @property
        def supports_auth(self) -> bool:
            return False

    hass.data[DATA_ALEXA_CONFIG] = NoAuthConfig(hass)
    async_setup_services(hass)

    with pytest.raises(ServiceValidationError, match="client_secret"):
        await _send(hass, **{ATTR_ENTITY_ID: [GONE]})
