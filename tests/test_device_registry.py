"""Device registry use of the sensor platform."""

from unittest.mock import AsyncMock, patch

from homeassistant.const import CONF_HOST
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_ecowitt_iot.const import CONF_MAC, DOMAIN


async def test_setup_registers_mac_and_removes_old_sub_devices(hass):
    mac = "aa:bb:cc:dd:ee:ff"
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="GW3000B-WIFIEEFF",
        data={CONF_HOST: "192.0.2.1", CONF_MAC: mac},
    )
    entry.add_to_hass(hass)
    registry = dr.async_get(hass)
    old = registry.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, "CH1 Soil")}
    )
    with patch("custom_components.ha_ecowitt_iot.coordinator.API") as api:
        api.return_value.sensor_info = {}
        api.return_value.request_loc_allinfo = AsyncMock(
            return_value={"mac": mac, "ver": "GW3000B_V1.2.4", "tempf": 52.5}
        )
        api.return_value.request_firmware_update_info = AsyncMock(return_value={})
        api.return_value.request_firmware_update_check = AsyncMock(return_value={})
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert registry.async_get(old.id) is None
    device = registry.async_get_device(connections={(dr.CONNECTION_NETWORK_MAC, mac)})
    assert device is not None
