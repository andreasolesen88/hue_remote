"""Hue lights and rooms (grouped_light) as Home Assistant lights."""
from __future__ import annotations

from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_TRANSITION,
    ATTR_XY_COLOR,
    ColorMode,
    LightEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import DOMAIN, HueCoordinator


def _name(data: dict, res: dict) -> str:
    if res["type"] == "grouped_light":
        owner = res.get("owner", {})
        group = data.get(owner.get("rtype"), {}).get(owner.get("rid"), {})
        return group.get("metadata", {}).get("name", "Hue gruppe")
    return res.get("metadata", {}).get("name", "Hue lys")


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    coordinator: HueCoordinator = hass.data[DOMAIN][entry.entry_id]
    known: set[str] = set()

    @callback
    def add_new() -> None:
        new = []
        for rtype in ("light", "grouped_light"):
            for rid, res in coordinator.data.get(rtype, {}).items():
                if rtype == "grouped_light" and res.get("owner", {}).get("rtype") not in ("room", "zone"):
                    continue
                if rid not in known:
                    known.add(rid)
                    new.append(HueLight(coordinator, rtype, rid))
        if new:
            add(new)

    add_new()
    entry.async_on_unload(coordinator.async_add_listener(add_new))


class HueLight(CoordinatorEntity[HueCoordinator], LightEntity):
    def __init__(self, coordinator: HueCoordinator, rtype: str, rid: str) -> None:
        super().__init__(coordinator)
        self._rtype, self._rid = rtype, rid
        self._attr_unique_id = f"hue_remote_{rid}"
        self._attr_name = _name(coordinator.data, self._res)
        if rtype == "grouped_light":
            self._attr_name = f"{self._attr_name} (rum)"
            self._attr_icon = "mdi:lightbulb-group"
        attrs = {"hue_type": "room" if rtype == "grouped_light" else "light"}
        owner = self._res.get("owner", {})
        if rtype == "light" and owner.get("rtype") == "device":
            dev = coordinator.data.get("device", {}).get(owner.get("rid"), {})
            pd = dev.get("product_data", {})
            if pd:
                attrs.update(model_id=pd.get("model_id"), product_name=pd.get("product_name"))
                self._attr_device_info = DeviceInfo(
                    identifiers={(DOMAIN, owner["rid"])},
                    name=dev.get("metadata", {}).get("name") or self._attr_name,
                    manufacturer=pd.get("manufacturer_name") or "Signify Netherlands B.V.",
                    model=pd.get("product_name"),
                    model_id=pd.get("model_id"),
                    sw_version=pd.get("software_version"),
                )
        self._attr_extra_state_attributes = attrs

    @property
    def _res(self) -> dict:
        return self.coordinator.data.get(self._rtype, {}).get(self._rid, {})

    @property
    def available(self) -> bool:
        return super().available and bool(self._res)

    @property
    def supported_color_modes(self) -> set[ColorMode]:
        r = self._res
        if self._rtype == "grouped_light":
            return {ColorMode.BRIGHTNESS}
        modes = set()
        if "color" in r:
            modes.add(ColorMode.XY)
        if "color_temperature" in r:
            modes.add(ColorMode.COLOR_TEMP)
        if not modes:
            modes.add(ColorMode.BRIGHTNESS if "dimming" in r else ColorMode.ONOFF)
        return modes

    @property
    def color_mode(self) -> ColorMode:
        modes = self.supported_color_modes
        ct = self._res.get("color_temperature", {})
        if ColorMode.COLOR_TEMP in modes and ct.get("mirek_valid") and ct.get("mirek"):
            return ColorMode.COLOR_TEMP
        return next(iter(sorted(modes, key=lambda m: m != ColorMode.XY)))

    @property
    def is_on(self) -> bool:
        return bool(self._res.get("on", {}).get("on"))

    @property
    def brightness(self) -> int | None:
        b = self._res.get("dimming", {}).get("brightness")
        return None if b is None else round(b * 255 / 100)

    @property
    def xy_color(self) -> tuple[float, float] | None:
        xy = self._res.get("color", {}).get("xy")
        return (xy["x"], xy["y"]) if xy else None

    @property
    def color_temp_kelvin(self) -> int | None:
        m = self._res.get("color_temperature", {}).get("mirek")
        return round(1_000_000 / m) if m else None

    @property
    def min_color_temp_kelvin(self) -> int:
        m = self._res.get("color_temperature", {}).get("mirek_schema", {}).get("mirek_maximum", 500)
        return round(1_000_000 / m)

    @property
    def max_color_temp_kelvin(self) -> int:
        m = self._res.get("color_temperature", {}).get("mirek_schema", {}).get("mirek_minimum", 153)
        return round(1_000_000 / m)

    async def async_turn_on(self, **kwargs: Any) -> None:
        body: dict[str, Any] = {"on": {"on": True}}
        if ATTR_BRIGHTNESS in kwargs:
            body["dimming"] = {"brightness": max(1.0, kwargs[ATTR_BRIGHTNESS] * 100 / 255)}
        if ATTR_XY_COLOR in kwargs:
            x, y = kwargs[ATTR_XY_COLOR]
            body["color"] = {"xy": {"x": x, "y": y}}
        if ATTR_COLOR_TEMP_KELVIN in kwargs:
            body["color_temperature"] = {"mirek": round(1_000_000 / kwargs[ATTR_COLOR_TEMP_KELVIN])}
        if ATTR_TRANSITION in kwargs:
            body["dynamics"] = {"duration": int(kwargs[ATTR_TRANSITION] * 1000)}
        await self.coordinator.api.put(self._rtype, self._rid, body)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        body: dict[str, Any] = {"on": {"on": False}}
        if ATTR_TRANSITION in kwargs:
            body["dynamics"] = {"duration": int(kwargs[ATTR_TRANSITION] * 1000)}
        await self.coordinator.api.put(self._rtype, self._rid, body)
        await self.coordinator.async_request_refresh()
