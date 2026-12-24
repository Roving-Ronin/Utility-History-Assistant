# Copyright (C) 2026 Roving Ronin
# SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
"""Utility History Assistant: move and merge energy, gas and water history.

A sidebar page that shows what old backups, databases and this Home Assistant hold.
It adds the older history to this Home Assistant only after a preview, and that can be undone.
"""

from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .api import async_register_api
from .const import DOMAIN, NAME, PANEL_URL, STATIC_URL
from .runtime import History

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type HistoryConfigEntry = ConfigEntry[History]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register what lasts until a restart: the page's script, the upload address and the commands."""
    await hass.http.async_register_static_paths(
        [StaticPathConfig(STATIC_URL, str(Path(__file__).parent / "frontend"), cache_headers=False)]
    )
    async_register_api(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: HistoryConfigEntry) -> bool:
    """Add the sidebar page."""
    version = str((await async_get_integration(hass, DOMAIN)).version)
    history = entry.runtime_data = History(hass, version)
    await history.async_start()
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL,
        webcomponent_name="utility-history-panel",
        module_url=f"{STATIC_URL}/utility-history-panel.js?v={version}",
        sidebar_title=NAME,
        sidebar_icon="mdi:database-clock",
        require_admin=True,
        config_panel_domain=DOMAIN,
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HistoryConfigEntry) -> bool:
    """Remove the page and everything uploaded."""
    frontend.async_remove_panel(hass, PANEL_URL)
    await entry.runtime_data.async_stop()
    return True
