"""Hue motion sensors' light level as Home Assistant illuminance sensors (lux)."""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import LIGHT_LUX
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import DOMAIN, HueCoordinator


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    main: HueCoordinator = hass.data[DOMAIN][entry.entry_id]
    known: set[str] = set()

    @callback
    def add_new() -> None:
        new = []
        for rid in (main.data or {}).get("light_level", {}):
            if rid not in known:
                known.add(rid)
                new.append(HueLightLevel(main, rid))
        if new:
            add(new)

    add_new()
    entry.async_on_unload(main.async_add_listener(add_new))


class HueLightLevel(CoordinatorEntity[HueCoordinator], SensorEntity):
    _attr_device_class = SensorDeviceClass.ILLUMINANCE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = LIGHT_LUX

    def __init__(self, coordinator: HueCoordinator, rid: str) -> None:
        super().__init__(coordinator)
        self._rid = rid
        self._attr_unique_id = f"hue_remote_light_level_{rid}"
        owner = self._res.get("owner", {})
        dev = (coordinator.data or {}).get("device", {}).get(owner.get("rid"), {})
        name = dev.get("metadata", {}).get("name") or "Hue lysmåler"
        self._attr_name = f"{name} lysniveau"
        pd = dev.get("product_data", {})
        if owner.get("rtype") == "device" and pd:
            self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, owner["rid"])}, name=name)

    @property
    def _res(self) -> dict:
        return (self.coordinator.data or {}).get("light_level", {}).get(self._rid, {})

    @property
    def available(self) -> bool:
        return super().available and bool(self._res)

    @property
    def native_value(self) -> float | None:
        ll = self._res.get("light", {})
        raw = (ll.get("light_level_report") or {}).get("light_level", ll.get("light_level"))
        if raw is None:
            return None
        # Hue reports 10000*log10(lux)+1.
        return round(10 ** ((raw - 1) / 10000), 1)

    @property
    def extra_state_attributes(self) -> dict:
        ll = self._res.get("light", {})
        return {
            "hue_type": "light_level",
            "sensor_enabled": self._res.get("enabled"),
            "last_report": (ll.get("light_level_report") or {}).get("changed"),
        }
