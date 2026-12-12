"""Hue motion sensors as Home Assistant binary sensors (motion)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
    UpdateFailed,
)

from . import DOMAIN, HueCoordinator

_LOGGER = logging.getLogger(__name__)
# A short motion can start and end between two polls; keep it "on" this long after the last report.
HOLD = timedelta(seconds=20)


class MotionCoordinator(DataUpdateCoordinator[dict[str, dict]]):
    """Polls only the motion resources, faster than the main coordinator."""

    def __init__(self, hass: HomeAssistant, main: HueCoordinator) -> None:
        super().__init__(hass, _LOGGER, name=f"{DOMAIN}_motion", update_interval=timedelta(seconds=5))
        self.api = main.api

    async def _async_update_data(self) -> dict[str, dict]:
        try:
            res = await self.api.request("GET", "/resource/motion")
        except Exception as err:  # noqa: BLE001
            raise UpdateFailed(str(err)) from err
        return {item["id"]: item for item in res.get("data", [])}


def _ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    main: HueCoordinator = hass.data[DOMAIN][entry.entry_id]
    motion = MotionCoordinator(hass, main)
    await motion.async_config_entry_first_refresh()
    known: set[str] = set()

    @callback
    def add_new() -> None:
        new = []
        for rid in motion.data or {}:
            if rid not in known:
                known.add(rid)
                new.append(HueMotion(motion, main, rid))
        if new:
            add(new)

    add_new()
    entry.async_on_unload(motion.async_add_listener(add_new))


class HueMotion(CoordinatorEntity[MotionCoordinator], BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.MOTION

    def __init__(self, coordinator: MotionCoordinator, main: HueCoordinator, rid: str) -> None:
        super().__init__(coordinator)
        self._rid = rid
        self._attr_unique_id = f"hue_remote_motion_{rid}"
        owner = self._res.get("owner", {})
        dev = main.data.get("device", {}).get(owner.get("rid"), {})
        name = dev.get("metadata", {}).get("name") or "Hue bevægelse"
        self._attr_name = f"{name} bevægelse"
        pd = dev.get("product_data", {})
        if owner.get("rtype") == "device" and pd:
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, owner["rid"])},
                name=name,
                manufacturer=pd.get("manufacturer_name") or "Signify Netherlands B.V.",
                model=pd.get("product_name"),
                model_id=pd.get("model_id"),
                sw_version=pd.get("software_version"),
            )

    @property
    def _res(self) -> dict:
        return (self.coordinator.data or {}).get(self._rid, {})

    @property
    def available(self) -> bool:
        return super().available and bool(self._res)

    @property
    def is_on(self) -> bool:
        m = self._res.get("motion", {})
        report = m.get("motion_report") or {}
        if report.get("motion", m.get("motion")):
            return True
        changed = _ts(report.get("changed"))
        return bool(changed and datetime.now(timezone.utc) - changed <= HOLD)

    @property
    def extra_state_attributes(self) -> dict:
        m = self._res.get("motion", {})
        return {
            "hue_type": "motion",
            "sensor_enabled": self._res.get("enabled"),
            "last_report": (m.get("motion_report") or {}).get("changed"),
        }
