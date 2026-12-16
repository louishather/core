"""Test the Alexa discovery log, alexa.list_discovered and the age filters."""

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from homeassistant.components.alexa import smart_home
from homeassistant.components.alexa.const import (
    CONF_FILTER,
    DATA_ALEXA_CONFIG,
    DATA_ALEXA_DISCOVERY_LOG,
    DOMAIN,
)
from homeassistant.components.alexa.discovery_log import AlexaDiscoveryLog
from homeassistant.components.alexa.services import (
    ATTR_ALL_UNEXPOSED,
    ATTR_DISCOVERED_ONLY,
    ATTR_DISCOVERED_WITHIN,
    ATTR_UNEXPOSED_ONLY,
    SERVICE_LIST_DISCOVERED,
    SERVICE_SEND_DELETE_REPORT,
    async_setup_services,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entityfilter

from .test_common import TEST_URL, MockConfig, get_new_request

EXPOSED = "light.exposed"
OLD = "light.old"
NEW = "light.new"
NEVER = "light.never_discovered"


@pytest.fixture
def config(hass: HomeAssistant) -> MockConfig:
    """Return an authorized config exposing the given lights, with the services set up."""
    config = MockConfig(hass)
    config._config[CONF_FILTER] = entityfilter.FILTER_SCHEMA(
        {"include_entities": [EXPOSED, OLD, NEW]}
    )
    config._store.authorized = True
    hass.data[DATA_ALEXA_CONFIG] = config
    hass.data[DATA_ALEXA_DISCOVERY_LOG] = AlexaDiscoveryLog(hass)
    async_setup_services(hass)
    for entity_id in (EXPOSED, OLD, NEW, NEVER):
        hass.states.async_set(entity_id, "on")
    return config


def _unexpose(config: MockConfig, *keep: str) -> None:
    config._config[CONF_FILTER] = entityfilter.FILTER_SCHEMA(
        {"include_entities": list(keep)}
    )


async def _discover(hass: HomeAssistant, config: MockConfig) -> None:
    msg = await smart_home.async_handle_message(
        hass, config, get_new_request("Alexa.Discovery", "Discover")
    )
    assert msg["event"]["header"]["name"] == "Discover.Response"


async def _call(hass: HomeAssistant, service: str, **data: object) -> dict:
    return await hass.services.async_call(
        DOMAIN, service, data, blocking=True, return_response=True
    )


async def test_discovery_is_logged_and_listed(
    hass: HomeAssistant, config: MockConfig, freezer: FrozenDateTimeFactory
) -> None:
    """Discovery records first and last times; listing says what's still exposed."""
    freezer.move_to("2026-12-01T10:00:00+00:00")
    await _discover(hass, config)
    freezer.move_to("2026-12-02T10:00:00+00:00")
    await _discover(hass, config)
    _unexpose(config, EXPOSED)

    listed = await _call(hass, SERVICE_LIST_DISCOVERED)
    old = next(e for e in listed["entities"] if e["entity_id"] == OLD)
    assert old == {
        "entity_id": OLD,
        "first_discovered": "2026-12-01T10:00:00+00:00",
        "last_discovered": "2026-12-02T10:00:00+00:00",
        "exposed": False,
    }
    assert NEVER not in {e["entity_id"] for e in listed["entities"]}

    unexposed = await _call(
        hass, SERVICE_LIST_DISCOVERED, **{ATTR_UNEXPOSED_ONLY: True}
    )
    assert [e["entity_id"] for e in unexposed["entities"]] == [NEW, OLD]


async def test_discovered_within_only_removes_recent(
    hass: HomeAssistant,
    config: MockConfig,
    freezer: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """Entities Alexa has had for longer than the period are left for a manual delete."""
    aioclient_mock.post(TEST_URL, text="", status=202)
    _unexpose(config, EXPOSED, OLD)
    freezer.move_to("2026-12-01T10:00:00+00:00")
    await _discover(hass, config)
    _unexpose(config, EXPOSED, OLD, NEW)
    freezer.move_to("2026-12-03T11:00:00+00:00")
    await _discover(hass, config)
    _unexpose(config, EXPOSED)

    response = await _call(
        hass,
        SERVICE_SEND_DELETE_REPORT,
        **{ATTR_ALL_UNEXPOSED: True, ATTR_DISCOVERED_WITHIN: timedelta(days=2)},
    )

    assert response == {
        "deleted": [NEW],
        "skipped_still_exposed": [EXPOSED],
        "skipped_not_discovered": [NEVER],
        "skipped_discovered_earlier": [OLD],
    }
    listed = await _call(hass, SERVICE_LIST_DISCOVERED)
    assert NEW not in {e["entity_id"] for e in listed["entities"]}


async def test_discovered_only_skips_unknown(
    hass: HomeAssistant, config: MockConfig, aioclient_mock: AiohttpClientMocker
) -> None:
    """Discovered only removes what Alexa has, however old."""
    aioclient_mock.post(TEST_URL, text="", status=202)
    await _discover(hass, config)
    _unexpose(config, EXPOSED)

    response = await _call(
        hass,
        SERVICE_SEND_DELETE_REPORT,
        **{ATTR_ALL_UNEXPOSED: True, ATTR_DISCOVERED_ONLY: True},
    )

    assert response["deleted"] == [NEW, OLD]
    assert response["skipped_not_discovered"] == [NEVER]


async def test_rediscovery_after_delete_restarts_the_clock(
    hass: HomeAssistant,
    config: MockConfig,
    freezer: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """An accepted delete drops the entry, so a later discovery counts from then."""
    aioclient_mock.post(TEST_URL, text="", status=202)
    freezer.move_to("2026-12-01T10:00:00+00:00")
    await _discover(hass, config)
    _unexpose(config, EXPOSED)
    await _call(
        hass,
        SERVICE_SEND_DELETE_REPORT,
        **{ATTR_DISCOVERED_ONLY: True, "entity_id": [OLD]},
    )
    _unexpose(config, EXPOSED, OLD)
    freezer.move_to("2026-12-05T10:00:00+00:00")
    await _discover(hass, config)

    listed = await _call(hass, SERVICE_LIST_DISCOVERED)
    old = next(e for e in listed["entities"] if e["entity_id"] == OLD)
    assert old["first_discovered"] == "2026-12-05T10:00:00+00:00"
