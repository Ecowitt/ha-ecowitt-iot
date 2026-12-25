from homeassistant.components.binary_sensor import (
    BinarySensorEntity,
    BinarySensorEntityDescription,
    BinarySensorDeviceClass,
)
import dataclasses
from typing import Any, Final
from wittiot import WittiotDataTypes
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONF_HOST,
    EntityCategory,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .const import DOMAIN
from .coordinator import EcowittDataUpdateCoordinator

BINARYSENSOR_DESCRIPTIONS = (
    BinarySensorEntityDescription(
        key="srain_piezo",
        translation_key="srain_piezo",
        icon="mdi:weather-rainy",
        device_class=BinarySensorDeviceClass.MOISTURE,  # 设备类别为湿度/漏水
    ),
)


LEAK_DETECTION_SENSOR: Final = {
    WittiotDataTypes.LEAK: BinarySensorEntityDescription(
        key="LEAK",
        icon="mdi:water-alert",
        device_class=BinarySensorDeviceClass.MOISTURE,  # 设备类别为湿度/漏水
    ),
    WittiotDataTypes.BATTERY_BINARY: BinarySensorEntityDescription(
        key="BATTERY_BINARY",
        icon="mdi:battery",
        device_class=BinarySensorDeviceClass.BATTERY,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
}

IOT_BINARYSENSOR_DESCRIPTIONS = (
    BinarySensorEntityDescription(
        key="rfnet_state",
        translation_key="rfnet_state",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    BinarySensorEntityDescription(
        key="iot_running",
        translation_key="iot_running",
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
)


def _collect_main_binary_sensors(
    coordinator: EcowittDataUpdateCoordinator,
    device_name: str,
    registered: set[str],
) -> list["MainDevEcowittBinarySensor"]:
    """构建尚未注册的主设备二进制传感器."""
    entities: list[MainDevEcowittBinarySensor] = []
    for desc in BINARYSENSOR_DESCRIPTIONS:
        if desc.key in coordinator.data and desc.key not in registered:
            entities.append(
                MainDevEcowittBinarySensor(coordinator, device_name, desc)
            )
            registered.add(desc.key)
    return entities


def _collect_sub_binary_sensors(
    coordinator: EcowittDataUpdateCoordinator,
    device_name: str,
    registered: set[str],
) -> list["SubDevEcowittBinarySensor"]:
    """构建尚未注册的子设备二进制传感器（漏水/电池状态）."""
    entities: list[SubDevEcowittBinarySensor] = []
    for key in coordinator.data:
        if key in registered:
            continue
        info = coordinator.api.sensor_info.get(key)
        if info is None or info["data_type"] not in LEAK_DETECTION_SENSOR:
            continue
        mapping = LEAK_DETECTION_SENSOR[info["data_type"]]
        description = dataclasses.replace(mapping, key=key, name=info["name"])
        entities.append(
            SubDevEcowittBinarySensor(
                coordinator, device_name, info["dev_type"], description
            )
        )
        registered.add(key)
    return entities


def _collect_iot_binary_sensors(
    coordinator: EcowittDataUpdateCoordinator,
    device_name: str,
    registered: set[str],
) -> list["IotDeviceBinarySensor"]:
    """构建尚未注册的 IoT 子设备二进制传感器."""
    if "iot_list" not in coordinator.data:
        return []
    desc_map = {desc.key: desc for desc in IOT_BINARYSENSOR_DESCRIPTIONS}
    entities: list[IotDeviceBinarySensor] = []
    for item in coordinator.data["iot_list"]["command"]:
        nickname = item.get("nickname")
        if nickname is None:
            continue
        for key in list(item):
            if key not in desc_map:
                continue
            desc = desc_map[key]
            composed_key = f"{nickname}_{desc.key}"
            if composed_key in registered:
                continue
            entities.append(
                IotDeviceBinarySensor(
                    coordinator=coordinator,
                    device_id=nickname,
                    description=dataclasses.replace(desc, key=composed_key),
                    unique_id=device_name,
                )
            )
            registered.add(composed_key)
    return entities


# 在设备设置函数中创建实体
async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """设置二进制传感器平台."""
    coordinator = hass.data[DOMAIN][entry.entry_id]
    device_name = entry.unique_id
    registered_main: set[str] = set()
    registered_sub: set[str] = set()
    registered_iot: set[str] = set()

    initial_entities: list[BinarySensorEntity] = []
    initial_entities.extend(
        _collect_main_binary_sensors(coordinator, device_name, registered_main)
    )
    initial_entities.extend(
        _collect_sub_binary_sensors(coordinator, device_name, registered_sub)
    )
    initial_entities.extend(
        _collect_iot_binary_sensors(coordinator, device_name, registered_iot)
    )
    async_add_entities(initial_entities)

    async def _process_new_data() -> None:
        new_entities: list[BinarySensorEntity] = []
        new_entities.extend(
            _collect_main_binary_sensors(coordinator, device_name, registered_main)
        )
        new_entities.extend(
            _collect_sub_binary_sensors(coordinator, device_name, registered_sub)
        )
        new_entities.extend(
            _collect_iot_binary_sensors(coordinator, device_name, registered_iot)
        )
        if new_entities:
            async_add_entities(new_entities)

    coordinator.async_add_listener(lambda: hass.async_create_task(_process_new_data()))


class MainDevEcowittBinarySensor(
    CoordinatorEntity[EcowittDataUpdateCoordinator],  # 继承 CoordinatorEntity
    BinarySensorEntity,  # 继承 BinarySensorEntity
):
    """Ecowitt 漏水检测二进制传感器."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: EcowittDataUpdateCoordinator,
        device_name: str,
        description: BinarySensorEntityDescription,
    ) -> None:
        """初始化漏水检测传感器."""
        super().__init__(coordinator)

        # 设置设备信息
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{device_name}")},
            manufacturer="Ecowitt",
            name=f"{device_name}",
            model=coordinator.data["ver"],
            configuration_url=f"http://{coordinator.config_entry.data[CONF_HOST]}",
        )

        # 设置唯一ID和实体描述
        self._attr_unique_id = f"{device_name}_{description.key}"
        self.entity_description = description
        self._sensor_key = description.key  # 存储用于数据访问的键
        self._my_tk = getattr(description, "translation_key", None)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if not self._my_tk:
            return
        from homeassistant.helpers.translation import async_get_translations
        lang = self.hass.config.language or "en"
        translations = await async_get_translations(self.hass, lang, "entity", [DOMAIN])
        key = f"component.{DOMAIN}.entity.binary_sensor.{self._my_tk}.name"
        name = translations.get(key)
        if name:
            self._attr_name = name

    @property
    def is_on(self) -> bool | None:
        """返回二进制传感器状态 (True 表示检测到漏水)."""
        # 从协调器获取当前数据
        value = self.coordinator.data.get(self.entity_description.key)
        if value is not None:
            return value != "No rain"
        return None  # 如果数据不可用返回None

    @property
    def available(self) -> bool:
        """实体是否可用"""
        return super().available and self._sensor_key in self.coordinator.data

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return entity specific state attributes."""
        last_seen = self.coordinator.data.get("_last_seen")
        if last_seen is not None:
            return {"last_seen": last_seen}
        return None


class SubDevEcowittBinarySensor(
    CoordinatorEntity[EcowittDataUpdateCoordinator],  # 继承 CoordinatorEntity
    BinarySensorEntity,  # 继承 BinarySensorEntity
):
    """Ecowitt 漏水检测二进制传感器."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: EcowittDataUpdateCoordinator,
        device_name: str,
        sensor_type: str,
        description: BinarySensorEntityDescription,
    ) -> None:
        """初始化漏水检测传感器."""
        super().__init__(coordinator)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{device_name}")},
            manufacturer="Ecowitt",
            name=f"{device_name}",
            model=coordinator.data["ver"],
            configuration_url=f"http://{coordinator.config_entry.data[CONF_HOST]}",
        )

        # 设置唯一ID和实体描述
        self._attr_unique_id = f"{device_name}_{description.key}"
        self.entity_description = description
        self._sensor_key = description.key  # 存储用于数据访问的键

    @property
    def is_on(self) -> bool | None:
        """返回二进制传感器状态 (True 表示检测到漏水)."""
        # 从协调器获取当前数据
        leak_value = self.coordinator.data.get(self.entity_description.key)
        if leak_value is not None:
            return leak_value != "Normal"  # 1=漏水(True)，0=正常(False)
        return None  # 如果数据不可用返回None

    @property
    def available(self) -> bool:
        """实体是否可用"""
        return super().available and self._sensor_key in self.coordinator.data

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return entity specific state attributes."""
        last_seen = self.coordinator.data.get("_last_seen")
        if last_seen is not None:
            return {"last_seen": last_seen}
        return None


class IotDeviceBinarySensor(CoordinatorEntity, BinarySensorEntity):
    """表示 IoT 设备的传感器实体"""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: EcowittDataUpdateCoordinator,
        device_id: str,
        description: BinarySensorEntityDescription,
        unique_id: str,
    ) -> None:
        """初始化 IoT 设备传感器"""
        super().__init__(coordinator)
        self.device_id = device_id
        self.entity_description = description
        self._attr_unique_id = f"{device_id}_{description.key}"

        # 设置设备信息
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{device_id}")},
            name=f"{device_id}",
            manufacturer="Ecowitt",
            model=coordinator.data["ver"],
            configuration_url=f"http://{coordinator.config_entry.data[CONF_HOST]}",
            via_device=(DOMAIN, unique_id),
        )

    @property
    def is_on(self) -> bool | None:
        """返回二进制传感器状态 (True 表示检测到漏水)."""
        """获取传感器值"""
        # # 从协调器获取设备数据
        if "iot_list" in self.coordinator.data:
            iot_data = self.coordinator.data["iot_list"]
            commands = iot_data["command"]
            for i, item in enumerate(commands):
                nickname = item.get("nickname")
                if nickname is None:
                    continue
                if nickname == self.device_id:
                    key = self.entity_description.key.split("_", 1)[1]
                    return item.get(key, None)
        return None  # 如果数据不可用返回None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return entity specific state attributes."""
        last_seen = self.coordinator.data.get("_last_seen")
        if last_seen is not None:
            return {"last_seen": last_seen}
        return None
