# Copyright (C) 2026 Roving Ronin
# SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
"""What the page calls: websocket commands and the upload address. Administrators only."""

from __future__ import annotations

import errno
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

import voluptuous as vol
from aiohttp import web
from homeassistant.components import websocket_api
from homeassistant.components.http import KEY_HASS, KEY_HASS_USER, HomeAssistantView
from homeassistant.core import HomeAssistant, callback
from homeassistant.util.ulid import ulid_now

from .const import DOMAIN, MAX_UPLOAD
from .engine.model import ROLE_NAMES
from .runtime import History
from .writer import WriteError

CHUNK = 4 * 1024 * 1024
AUTOMATIC = "automatic"
NOT_USED = "none"


def _history(hass: HomeAssistant) -> History | None:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    return entries[0].runtime_data if entries else None


@callback
def async_register_api(hass: HomeAssistant) -> None:
    """Register the commands and the upload address."""
    hass.http.register_view(UploadView)
    for command in (ws_subscribe, ws_read, ws_remove, ws_choose, ws_files, ws_add_file, ws_report,
                    ws_preview, ws_write, ws_undo, ws_finish):
        websocket_api.async_register_command(hass, command)


def _get(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> History | None:
    """The running integration, with the message's source checked. Answers with an error when either is missing."""
    history = _history(hass)
    if history is None or ("source" in msg and msg["source"] not in history.items):
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "That source is no longer here. Reload the page.")
        return None
    return history


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/subscribe"})
@callback
def ws_subscribe(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Send the page's state now and on every change."""
    if (history := _get(hass, connection, msg)) is None:
        return

    @callback
    def send() -> None:
        connection.send_event(msg["id"], history.state())

    connection.subscriptions[msg["id"]] = history.async_listen(send)
    connection.send_result(msg["id"])
    send()


@websocket_api.require_admin
@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/read", vol.Required("source"): str, vol.Optional("key"): str,
})
@callback
def ws_read(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Read a source (again), with its encryption key when it needs one."""
    if (history := _get(hass, connection, msg)) is None:
        return
    history.start_reading(msg["source"], msg.get("key", "").strip() or None)
    connection.send_result(msg["id"])


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/remove", vol.Required("source"): str})
@websocket_api.async_response
async def ws_remove(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Take a source off the page."""
    if (history := _get(hass, connection, msg)) is None:
        return
    await history.async_remove(msg["source"])
    connection.send_result(msg["id"])


@websocket_api.require_admin
@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/choose", vol.Required("source"): str, vol.Required("statistic_id"): str,
    vol.Required("role"): vol.In([AUTOMATIC, NOT_USED, *ROLE_NAMES]),
})
@websocket_api.async_response
async def ws_choose(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Correct what a sensor measured."""
    if (history := _get(hass, connection, msg)) is None:
        return
    role = msg["role"]
    await history.async_choose(
        msg["source"], msg["statistic_id"], None if role == NOT_USED else role, automatic=role == AUTOMATIC
    )
    connection.send_result(msg["id"])


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/files"})
@websocket_api.async_response
async def ws_files(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """List the backups, databases and meter data already on this system."""
    if (history := _get(hass, connection, msg)) is None:
        return
    found = await hass.async_add_executor_job(history.find_files)
    connection.send_result(msg["id"], [{"path": path, "size": size} for path, (_, size) in found.items()])


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/add_file", vol.Required("path"): str})
@websocket_api.async_response
async def ws_add_file(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Add one of the files listed. Any other path is refused."""
    if (history := _get(hass, connection, msg)) is None:
        return
    found = await hass.async_add_executor_job(history.find_files)
    if msg["path"] not in found:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "That file is no longer there.")
        return
    path, size = found[msg["path"]]
    history.add_file(path.name, path, size, uploaded=False)
    connection.send_result(msg["id"])


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/report"})
@callback
def ws_report(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The result as text, to download."""
    if (history := _get(hass, connection, msg)) is not None:
        connection.send_result(msg["id"], {"text": history.report_text()})


@websocket_api.require_admin
@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/preview", vol.Optional("targets", default=dict): {vol.In(list(ROLE_NAMES)): str},
    vol.Optional("also", default=dict): {vol.In(list(ROLE_NAMES)): [str]},
})
@websocket_api.async_response
async def ws_preview(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """What writing the joined history would change. Changes nothing."""
    if (history := _get(hass, connection, msg)) is None:
        return
    try:
        connection.send_result(msg["id"], await history.async_preview(msg["targets"], msg["also"]))
    except WriteError as err:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_ALLOWED, str(err))


def _start(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any], command: str) -> None:
    if (history := _get(hass, connection, msg)) is None:
        return
    try:
        getattr(history, f"async_start_{command}")(msg["preview" if command == "write" else "write"])
    except WriteError as err:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_ALLOWED, str(err))
    else:
        connection.send_result(msg["id"])


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/write", vol.Required("preview"): str})
@callback
def ws_write(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Write exactly what a preview showed."""
    _start(hass, connection, msg, "write")


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/undo", vol.Required("write"): str})
@callback
def ws_undo(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Undo the newest write."""
    _start(hass, connection, msg, "undo")


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/finish", vol.Required("write"): str})
@callback
def ws_finish(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Finish a write that was interrupted."""
    _start(hass, connection, msg, "finish")


class UploadView(HomeAssistantView):
    """Takes a backup, database or meter data as the request's body, straight to disk."""

    url = f"/api/{DOMAIN}/upload"
    name = f"api:{DOMAIN}:upload"

    async def post(self, request: web.Request) -> web.Response:
        """Save the file and start reading it."""
        if not request[KEY_HASS_USER].is_admin:
            return self.json_message("Only administrators can do this.", 403)
        hass = request.app[KEY_HASS]
        history = _history(hass)
        if history is None or history.folder is None:
            return self.json_message("Utility History Assistant isn't running.", 404)
        # The name is only shown: the file itself is saved under one of our own
        name = PurePosixPath(PureWindowsPath(request.query.get("name", "")).name).name[:120] or "backup"
        if (request.content_length or 0) > MAX_UPLOAD:
            return self.json_message("That file is too big.", 413)
        path = history.folder / ulid_now()
        try:
            size = await _async_save(hass, request, path)
        except _TooBig:
            await hass.async_add_executor_job(path.unlink, True)
            return self.json_message("That file is too big.", 413)
        except OSError as err:
            await hass.async_add_executor_job(path.unlink, True)
            if err.errno == errno.ENOSPC:
                return self.json_message("There isn't enough free space on this system for that file.", 507)
            raise
        except BaseException:  # the browser went away, or Home Assistant is stopping
            hass.async_add_executor_job(path.unlink, True)
            raise
        item = history.add_file(name, path, size, uploaded=True)
        return self.json({"id": item.id})


class _TooBig(Exception):
    """More came than allowed."""


async def _async_save(hass: HomeAssistant, request: web.Request, path: Path) -> int:
    size = 0
    file = await hass.async_add_executor_job(path.open, "wb")
    try:
        async for chunk in request.content.iter_chunked(CHUNK):
            size += len(chunk)
            if size > MAX_UPLOAD:
                raise _TooBig
            await hass.async_add_executor_job(file.write, chunk)
    finally:
        await hass.async_add_executor_job(file.close)
    return size
