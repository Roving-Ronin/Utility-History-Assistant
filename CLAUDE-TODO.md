# CLAUDE-TODO

Work that's planned, waiting on something, or decided against, with what's needed to pick it up again. Read
this at the start of a session (CLAUDE.md points here); update it when an item moves, and delete items once
they're released. Newest decisions win: date each status line. "Proposed" means the maintainer hasn't agreed it yet.

## Waiting

### Analyser on real data
**Status (2026-12-24):** a standalone read-only script (`ha_energy_analyser.py`, not in this repo yet) reads backups
(encrypted too), raw databases and config folders, and reports roles, timelines, gaps, resets, overlaps and a monthly
energy balance. Passes its tests on made-up data. **Waiting on the maintainer** to run it on his old and current
backups. It settles:
- whether Energy Manager records its own energy statistics beside Sigenergy Local Modbus, and under what names
- whether the sensor matching holds on his real entity names.

Then, proposed: move it into `engine/`, split into reading, matching and joining.

### Repo setup
**Status (2026-12-24):** workflows, forms, licences, docs and skeleton in place, from UBA's.
- **Topics**: the HACS validator fails until the repo has some (About → topics).
- **Discussions**: turn on (the issue forms link there).
- **Google Drive backup**: skips itself with a notice until its three secrets (`GDRIVE_CLIENT_ID`,
  `GDRIVE_CLIENT_SECRET`, `GDRIVE_REFRESH_TOKEN`) are added. UBA's copy fails instead, so it's kept disabled there.
- **Brand artwork**: a placeholder icon only. Needs icon, logo and README banner from the maintainer.

## Planned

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
