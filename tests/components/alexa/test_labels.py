"""Test exposing entities to Alexa by label."""

from typing import Any

import pytest
from pytest_homeassistant.common import MockConfigEntry

from homeassistant.components.alexa import smart_home
from homeassistant.components.alexa.const import (
    CONF_ALIAS_ONLY_LABEL,
    CONF_EXPOSE_LABEL,
    CONF_FILTER,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    device_registry as dr,
    entity_registry as er,
    entityfilter,
    label_registry as lr,
)
from homeassistant.helpers.entity_registry import COMPUTED_NAME, RegistryEntryHider

from .test_common import get_new_request

SWITCH = "switch.plug"


def _config(hass: HomeAssistant, **options: Any) -> smart_home.AlexaConfig:
    """Return an AlexaConfig with an empty filter plus the given options."""
    filter_conf = options.pop(CONF_FILTER, {})
    return smart_home.AlexaConfig(
        hass, {CONF_FILTER: entityfilter.FILTER_SCHEMA(filter_conf), **options}
    )


@pytest.fixture
def labels(label_registry: lr.LabelRegistry) -> dict[str, str]:
    """Create the Alexa and aliasOnly labels."""
    return {
        "alexa": label_registry.async_create("Alexa").label_id,
        "alias_only": label_registry.async_create("aliasOnly").label_id,
    }


@pytest.fixture
def device(hass: HomeAssistant, device_registry: dr.DeviceRegistry) -> dr.DeviceEntry:
    """Create a device to attach entities to."""
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    return device_registry.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("test", "plug")}
    )


def _switch(
    entity_registry: er.EntityRegistry,
    *,
    unique_id: str = "plug",
    device_id: str | None = None,
    **kwargs: Any,
) -> er.RegistryEntry:
    """Register a switch entity."""
    return entity_registry.async_get_or_create(
        "switch",
        "test",
        unique_id,
        suggested_object_id=unique_id,
        device_id=device_id,
        **kwargs,
    )


@pytest.mark.parametrize("expose_label", ["Alexa", "alexa"], ids=["name", "id"])
@pytest.mark.usefixtures("labels")
async def test_expose_entity_label(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, expose_label: str
) -> None:
    """Entities with the label are exposed, others are not."""
    labelled = _switch(entity_registry)
    entity_registry.async_update_entity(labelled.entity_id, labels={"alexa"})
    other = _switch(entity_registry, unique_id="other")
    config = _config(hass, **{CONF_EXPOSE_LABEL: expose_label})

    assert config.should_expose(labelled.entity_id)
    assert not config.should_expose(other.entity_id)
    assert not config.should_expose("switch.not_in_registry")


async def test_label_change_applies_live(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, labels: dict[str, str]
) -> None:
    """Adding a label takes effect without reloading the config."""
    entity = _switch(entity_registry)
    config = _config(hass, **{CONF_EXPOSE_LABEL: "Alexa"})
    assert not config.should_expose(entity.entity_id)

    entity_registry.async_update_entity(entity.entity_id, labels={labels["alexa"]})

    assert config.should_expose(entity.entity_id)


@pytest.mark.parametrize(
    ("entity_kwargs", "exposed"),
    [
        pytest.param({}, True, id="main_entity"),
        pytest.param({"entity_category": EntityCategory.CONFIG}, False, id="config"),
        pytest.param(
            {"entity_category": EntityCategory.DIAGNOSTIC}, False, id="diagnostic"
        ),
        pytest.param({"hidden_by": RegistryEntryHider.USER}, False, id="hidden"),
    ],
)
async def test_expose_device_label(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
    labels: dict[str, str],
    device: dr.DeviceEntry,
    entity_kwargs: dict[str, Any],
    exposed: bool,
) -> None:
    """A device label exposes the device's main entities only."""
    device_registry.async_update_device(device.id, labels={labels["alexa"]})
    entity = _switch(entity_registry, device_id=device.id, **entity_kwargs)
    config = _config(hass, **{CONF_EXPOSE_LABEL: "Alexa"})

    assert config.should_expose(entity.entity_id) is exposed


@pytest.mark.usefixtures("labels")
async def test_missing_label_exposes_nothing(
    hass: HomeAssistant, entity_registry: er.EntityRegistry
) -> None:
    """An expose label that doesn't exist exposes nothing."""
    entity = _switch(entity_registry)
    entity_registry.async_update_entity(entity.entity_id, labels={"alexa"})
    config = _config(hass, **{CONF_EXPOSE_LABEL: "Nope"})

    assert not config.should_expose(entity.entity_id)


@pytest.mark.usefixtures("labels")
async def test_filter_takes_precedence(
    hass: HomeAssistant, entity_registry: er.EntityRegistry
) -> None:
    """A non-empty filter is used instead of the label."""
    entity = _switch(entity_registry)
    entity_registry.async_update_entity(entity.entity_id, labels={"alexa"})
    config = _config(
        hass,
        **{
            CONF_EXPOSE_LABEL: "Alexa",
            CONF_FILTER: {"include_entities": ["switch.something_else"]},
        },
    )

    assert not config.should_expose(entity.entity_id)


@pytest.mark.parametrize(
    ("aliases", "exposed", "name"),
    [
        pytest.param(
            [COMPUTED_NAME, "Plug alias"], True, "Plug alias", id="skips_computed"
        ),
        pytest.param(["First", "Second"], True, "First", id="first_alias"),
        pytest.param([COMPUTED_NAME], False, None, id="only_computed"),
        pytest.param([], False, None, id="no_aliases"),
    ],
)
async def test_alias_only(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    labels: dict[str, str],
    aliases: list[str | er.ComputedNameType],
    exposed: bool,
    name: str | None,
) -> None:
    """Alias-only entities need a user alias, which becomes the Alexa name."""
    entity = _switch(entity_registry)
    entity_registry.async_update_entity(
        entity.entity_id,
        labels={labels["alexa"], labels["alias_only"]},
        aliases=aliases,
    )
    config = _config(
        hass, **{CONF_EXPOSE_LABEL: "Alexa", CONF_ALIAS_ONLY_LABEL: "aliasOnly"}
    )

    assert config.should_expose(entity.entity_id) is exposed
    assert config.label_name(entity.entity_id) == name


async def test_alias_only_via_device(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
    labels: dict[str, str],
    device: dr.DeviceEntry,
) -> None:
    """The alias-only label also applies through the device."""
    device_registry.async_update_device(
        device.id, labels={labels["alexa"], labels["alias_only"]}
    )
    entity = _switch(entity_registry, device_id=device.id)
    config = _config(
        hass, **{CONF_EXPOSE_LABEL: "Alexa", CONF_ALIAS_ONLY_LABEL: "aliasOnly"}
    )
    assert not config.should_expose(entity.entity_id)

    entity_registry.async_update_entity(entity.entity_id, aliases=["Telly plug"])

    assert config.should_expose(entity.entity_id)
    assert config.label_name(entity.entity_id) == "Telly plug"


async def test_discovery_uses_labels_and_alias_name(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, labels: dict[str, str]
) -> None:
    """Discovery returns only labelled entities, named by alias when alias-only."""
    plain = _switch(entity_registry, unique_id="plain", original_name="Plain plug")
    entity_registry.async_update_entity(plain.entity_id, labels={labels["alexa"]})
    aliased = _switch(entity_registry, unique_id="aliased")
    entity_registry.async_update_entity(
        aliased.entity_id,
        labels={labels["alexa"], labels["alias_only"]},
        aliases=[COMPUTED_NAME, "Greenhouse plug"],
    )
    unlabelled = _switch(entity_registry, unique_id="unlabelled")
    for entry in (plain, aliased, unlabelled):
        hass.states.async_set(entry.entity_id, "on", {"friendly_name": "Some plug"})
    config = _config(
        hass, **{CONF_EXPOSE_LABEL: "Alexa", CONF_ALIAS_ONLY_LABEL: "aliasOnly"}
    )
    await config.async_initialize()

    msg = await smart_home.async_handle_message(
        hass, config, get_new_request("Alexa.Discovery", "Discover")
    )

    names = {
        endpoint["endpointId"]: endpoint["friendlyName"]
        for endpoint in msg["event"]["payload"]["endpoints"]
    }
    assert names == {"switch#plain": "Plain plug", "switch#aliased": "Greenhouse plug"}
