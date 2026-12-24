# CLAUDE-TODO

Work that's planned, waiting on something, or decided against, with what's needed to pick it up again. Read
this at the start of a session (CLAUDE.md points here); update it when an item moves, and delete items once
they're released. Newest decisions win: date each status line. "Proposed" means the maintainer hasn't agreed it yet.

## Waiting

### The page on real data
**Status (2026-12-25):** the maintainer read his current Home Assistant (Energy Manager with Sigenergy Local Modbus
beside it) with v0.1.0b1. Fixed in v0.1.0b2 (see the CHANGELOG). Learned:
- That instance starts 15 Sep 2025. Solar before it is there from PVOutput (July 2022 on); grid and battery from
  18 July to 15 Sep 2025, and all grid history before that, need the old instances. **Waiting on those backups.**
- **Energy Manager does record energy**: everything there from 15 Sep 2025 to June 2026 is its own, `sigenergy_*`
  included (its modbus YAML). Sigenergy Local Modbus (`sigen_*`) starts 12 June 2026. Recognised since v0.1.0b3.
- Energy Manager's FoxESS, Fronius and GoodWe setups have no energy counters of their own, only the totals it works out.
- Still open: how long a multi-GB backup takes; whether PVOutput's amounts agree with the meters.

### Repo setup
**Status (2026-12-25):** done, except:
- **Manifest categories**: the HACS validator warns there are none (developers.home-assistant.io, integration categories).
- **Google Drive backup**: skips itself with a notice until its three secrets (`GDRIVE_CLIENT_ID`,
  `GDRIVE_CLIENT_SECRET`, `GDRIVE_REFRESH_TOKEN`) are added. UBA's copy fails instead, so it's kept disabled there.

### The weekly check of other integrations
**Status (2026-12-25):** built for v0.1.0b3. Waiting on the maintainer to turn on "Allow GitHub Actions to create and
approve pull requests". Undecided: Huawei's external meters (positive or negative energy: which one is import?).

## Planned

### A website (GitHub Pages)
**Status (2026-12-25):** the maintainer asked what it could do; proposed in chat, not agreed. The known integrations with
their sensors, versions and last check, a form that makes a new integration's file, and a tool that says which meter a
sensor name is. Later, perhaps: reading a database in the browser with `engine/` (pure Python) through Pyodide.

### First version: export, import and merge
**Status (2026-12-24):** proposed in chat, not agreed in detail.
- Sources first: backups and databases, since old instances can be turned into backups. Later: a live instance over its
  WebSocket API, and MariaDB / PostgreSQL.
- One portable export file: statistics, their metadata, the Energy dashboard's settings and the source instance.
- **A timeline per meter role** (solar, grid in / out, battery charge / discharge, gas, water), not sensor to sensor.
  Grid is one connection whatever the inverter, so join it. Solar and battery hardware that was replaced stays a source
  of its own (the Energy dashboard takes several).
- **Joining running totals**: shift the old rows to meet the start of the new ones, so live data isn't touched. Check
  that negative sums show correctly in the Energy dashboard before relying on it.
- Two sensors over the same hours: use one, never add them.
- The user's choices on the page aren't kept over a restart: store them once there's something to import.
- Dry run with monthly totals before and after, then a snapshot of what's about to change, so it can be undone.
- Out of scope: raw state history and 5-minute statistics (no supported way to import them).

### The maintainer's own history (the first real test)
Huawei Solar (WLCRS), solar only, no battery, removed late June 2025 → Sigenergy SigenStor (Sigenergy Local Modbus)
live 18 July 2025 → later with Energy Manager as well. The gap has no solar (correct), but grid import may be missing.

### Retailer or network interval data (NEM12)
**Status (2026-12-24):** idea. Would fill gaps such as the one above from the meter itself.

### Huawei Solar with a battery
**Status (2026-12-24):** idea. The inverter's yield includes battery discharge, so solar = yield - discharge + charge:
needs a series worked out from several old ones.
