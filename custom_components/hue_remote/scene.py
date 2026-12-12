"""Hue scenes as Home Assistant scenes, named "<Room> <Scene>"."""
from __future__ import annotations

from typing import Any

from homeassistant.components.scene import Scene
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import DOMAIN, HueCoordinator


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    coordinator: HueCoordinator = hass.data[DOMAIN][entry.entry_id]
    known: set[str] = set()

    @callback
    def add_new() -> None:
        new = [HueScene(coordinator, rid) for rid in coordinator.data.get("scene", {}) if rid not in known]
        known.update(s._rid for s in new)
        if new:
            add(new)

    add_new()
    entry.async_on_unload(coordinator.async_add_listener(add_new))


class HueScene(CoordinatorEntity[HueCoordinator], Scene):
    def __init__(self, coordinator: HueCoordinator, rid: str) -> None:
        super().__init__(coordinator)
        self._rid = rid
        res = coordinator.data["scene"][rid]
        grp = res.get("group", {})
        room = coordinator.data.get(grp.get("rtype"), {}).get(grp.get("rid"), {})
        room_name = room.get("metadata", {}).get("name", "")
        self._attr_unique_id = f"hue_remote_scene_{rid}"
        self._attr_name = f"{room_name} {res.get('metadata', {}).get('name', 'Scene')}".strip()
        self._attr_extra_state_attributes = {"room": room_name, "hue_group_id": grp.get("rid")}

    async def async_activate(self, **kwargs: Any) -> None:
        await self.coordinator.api.put("scene", self._rid, {"recall": {"action": "active"}})
        await self.coordinator.async_request_refresh()
