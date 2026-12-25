"""Sensor platform naming and dynamic entity behaviour."""

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.const import CONF_HOST, UnitOfTemperature
from homeassistant.helpers import entity_registry as er
from homeassistant.util.unit_conversion import TemperatureConverter
from pytest_homeassistant_custom_component.common import MockConfigEntry
from wittiot import WittiotDataTypes

from custom_components.ha_ecowitt_iot.const import (
    CONF_MAC,
    CONF_SENSOR_ID_MAP,
    DOMAIN,
)


async def _setup_entry(hass, entry, api, sensor_info):
    api.sensor_info = sensor_info
    api.request_firmware_update_info = AsyncMock(return_value={})
    api.request_firmware_update_check = AsyncMock(return_value={})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return hass.data[DOMAIN][entry.entry_id]


def _expected_fahrenheit_to_hass_state(value: float) -> float:
    """Convert the integration's native °F value to the metric test unit."""
    return TemperatureConverter.convert(
        value,
        UnitOfTemperature.FAHRENHEIT,
        UnitOfTemperature.CELSIUS,
    )


async def test_custom_named_sub_sensors_keep_gateway_names(hass):
    """Gateway custom names must not be overwritten by generic translations (#99)."""
    mac = "aa:bb:cc:dd:ee:ff"
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="GW3000B-WIFIEEFF",
        data={CONF_HOST: "192.0.2.1", CONF_MAC: mac},
    )
    entry.add_to_hass(hass)
    sensor_info = {
        "temp_ch1": {
            "dev_type": "CH1 T&H",
            "name": "Living Room Temperature",
            "data_type": WittiotDataTypes.TEMPERATURE,
            "translation_key": "tandh_temp",
            "custom_name": True,
        },
        "humidity_ch1": {
            "dev_type": "CH1 T&H",
            "name": "Living Room Humidity",
            "data_type": WittiotDataTypes.HUMIDITY,
            "translation_key": "tandh_humidity",
            "custom_name": True,
        },
        "temp_ch2": {
            "dev_type": "CH2 T&H",
            "name": "T&H Temp CH2",
            "data_type": WittiotDataTypes.TEMPERATURE,
            "translation_key": "tandh_temp",
        },
    }
    with patch("custom_components.ha_ecowitt_iot.coordinator.API") as api:
        api.return_value.request_loc_allinfo = AsyncMock(
            return_value={
                "mac": mac,
                "ver": "GW3000B_V1.2.4",
                "temp_ch1": 21.5,
                "humidity_ch1": "50",
                "temp_ch2": 18.0,
            }
        )
        await _setup_entry(hass, entry, api.return_value, sensor_info)

    registry = er.async_get(hass)
    entity_ids = {
        entity.unique_id: entity.entity_id
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id)
        if entity.domain == "sensor"
    }

    def friendly_name(key: str) -> str:
        state = hass.states.get(entity_ids[f"{entry.unique_id}_{key}"])
        assert state is not None
        return state.attributes["friendly_name"]

    assert "Living Room Temperature" in friendly_name("temp_ch1")
    assert "T&H Temp" not in friendly_name("temp_ch1")
    assert "Living Room Humidity" in friendly_name("humidity_ch1")
    assert "T&H Temp CH2" in friendly_name("temp_ch2")


async def test_new_sensor_id_does_not_reload_and_new_entity_updates(hass):
    """Persisting a learned sensor id must not reload/freeze new entities (#100)."""
    mac = "aa:bb:cc:dd:ee:ff"
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="GW3000B-WIFIEEFF",
        data={CONF_HOST: "192.0.2.1", CONF_MAC: mac},
    )
    entry.add_to_hass(hass)
    sensor_info = {
        "temp_ch1": {
            "dev_type": "CH1 T&H",
            "name": "T&H Temp CH1",
            "data_type": WittiotDataTypes.TEMPERATURE,
            "translation_key": "tandh_temp",
        }
    }
    initial = {"mac": mac, "ver": "GW3000B_V1.2.4", "tempf": 52.5}
    with_new_sensor = {
        **initial,
        "temp_ch1": 21.0,
        "temph_ch1_id": "A1B2",
    }
    updated = {**with_new_sensor, "temp_ch1": 22.5}

    with patch("custom_components.ha_ecowitt_iot.coordinator.API") as api:
        api.return_value.request_loc_allinfo = AsyncMock(return_value=initial)
        coordinator = await _setup_entry(hass, entry, api.return_value, sensor_info)
        assert entry.data.get(CONF_SENSOR_ID_MAP) is None

        api.return_value.request_loc_allinfo = AsyncMock(
            return_value=with_new_sensor
        )
        with patch.object(
            hass.config_entries, "async_reload", new_callable=AsyncMock
        ) as reload_mock:
            await coordinator.async_refresh()
            await hass.async_block_till_done()

        reload_mock.assert_not_awaited()
        assert hass.data[DOMAIN][entry.entry_id] is coordinator
        assert entry.data[CONF_SENSOR_ID_MAP] == {"temph_ch1": "A1B2"}

        registry = er.async_get(hass)
        entity_id = registry.async_get_entity_id(
            "sensor", DOMAIN, f"{entry.unique_id}_temp_ch1"
        )
        assert entity_id is not None
        assert float(hass.states.get(entity_id).state) == pytest.approx(
            _expected_fahrenheit_to_hass_state(21.0), abs=0.01
        )

        api.return_value.request_loc_allinfo = AsyncMock(return_value=updated)
        await coordinator.async_refresh()
        await hass.async_block_till_done()
        assert float(hass.states.get(entity_id).state) == pytest.approx(
            _expected_fahrenheit_to_hass_state(22.5), abs=0.01
        )
