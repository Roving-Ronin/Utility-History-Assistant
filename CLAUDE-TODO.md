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
- **An old instance** (Sigenergy Local Modbus): 17 Jul 2025 to 21 Sep 2026, so it covers the stretch the current one
  lacks. Reads well since v0.1.0b4: every month is plausible. **Waiting:** its backup added beside the current instance.
- **The Huawei instance**: 31 May 2024 to 24 Jun 2025, two inverters, a tariff each for grid import. Read with v0.1.0b5;
  what it showed is fixed in v0.1.0b6. There is no earlier instance (maintainer,
  2026-12-25), so grid history before it, and from 24 Jun to 17 Jul 2025, comes from interval data (NEM12 below).
- Idea: when nothing else covers a gap, a lifetime counter knows how much it counted meanwhile, and a daily one doesn't.
- Still open: how long a multi-GB backup takes; whether PVOutput's amounts agree with the meters.

### Repo setup
**Status (2026-12-25):** done, except:
- **Manifest categories**: the HACS validator warns there are none (developers.home-assistant.io, integration categories).
- **Google Drive backup**: skips itself with a notice until its three secrets (`GDRIVE_CLIENT_ID`,
  `GDRIVE_CLIENT_SECRET`, `GDRIVE_REFRESH_TOKEN`) are added. UBA's copy fails instead, so it's kept disabled there.

### The weekly check of other integrations
**Status (2026-12-25):** built for v0.1.0b3. Waiting on the maintainer to turn on "Allow GitHub Actions to create and
approve pull requests". Undecided: Huawei's external meters (positive or negative energy: which one is import?).

### More inverters and batteries
**Status (2026-12-25):** the maintainer wants inverter and battery integrations only (and PVOutput). Sungrow, Solarman,
FoxESS, AlphaESS, GoodWe and Powerwall added for v0.1.0b4, Fronius and Growatt for v0.1.0b5. Not read yet: Enphase, SMA,
Solax, SolarEdge's own integrations, Growatt through Grott, sunsynk (kellerza), Tesla Fleet and Teslemetry. Undecided: Deye's Today / Total Energy, a Solarman
meter's positive and negative energy, a micro inverter's plain Energy.

## Planned

### The website (GitHub Pages)
**Status (2026-12-25):** built: the integrations, the sensor name tool and the form. Pages is on (source: GitHub Actions).
Ideas, not agreed: a guide to getting backups off old instances; reading a database in the browser with `engine/`
(pure Python) through Pyodide.

### Adding the history to Home Assistant
**Status (2026-12-25):** built for v0.1.0b8: preview, write, undo, finishing after an interruption (see CLAUDE.md's rules).
**Waiting:** the maintainer's joined report, then his own system. Not built, not agreed in detail:
- **Every sensor of a meter, and costs** (agreed by the maintainer 2026-12-25, for v0.1.0b11): tick boxes for each meter's sensors here,
  as one hourly history fits daily, weekly, yearly and lifetime sensors alike. Ticked at first: the dashboard's, and the same
  meter from the same integration. Offered: other copies that agree. Costs as recorded, joined the same way, `$` read as this
  Home Assistant's currency. Never priced from kWh here: that's for UTA and UBA.
- Repairing what this Home Assistant recorded wrongly itself (totals that restarted): only noted in the preview.
- **Reading another Home Assistant directly** (asked by the maintainer 2026-12-25), instead of its backup: the user types its
  address and a long-lived access token on the page; read-only, over its WebSocket API (`recorder/list_statistic_ids`,
  `recorder/statistics_during_period`, `energy/get_prefs`, the entity registry). The token is used once and never kept.
- An export file: statistics, metadata, the dashboard's settings. MariaDB / PostgreSQL sources.
- The choices and files on the page aren't kept over a restart, so not over an update either.
- Out of scope: raw state history and 5-minute statistics (no supported way to import them).

### The maintainer's own history (the first real test)
Huawei Solar (WLCRS), solar only, no battery, removed late June 2025 → Sigenergy SigenStor (Sigenergy Local Modbus)
live 18 July 2025 → later with Energy Manager as well. The gap has no solar (correct), but grid import may be missing.

### Electricity meter data (NEM12)
**Status (2026-12-25):** built for v0.1.0b7, from four files of the maintainer's (Essential Energy, January 2021 to June
2023). The same readings in two layouts agree exactly. Listed on the website beside the integrations (his idea).
- With three more files the maintainer's grid history is complete from January 2021 to June 2025. Missing: 1 to 17 Jul 2025.
  The meter has 5% more import and 2.5% more export than the Huawei instance recorded (not known why).
- Files saved again from Excel work: padded with commas, and their times turned into 2.02507E+13.
- Not read: NEM13 (a reading every few months), retailers' own layouts, .zip files. Add a layout when someone has one.
- **PVOutput's own import and export** (the maintainer's daily exports, 2022 to 2025) agree with the meter to within 1% in the
  years to June 2024 and 2025. PVOutput Uploader only brings generation and consumption into Home Assistant. Without a
  battery, their difference is the net grid use: an idea for homes with no meter data, less exact than it, as import and
  export within an hour cancel out. Daily totals can't be placed in hours.
- Solar before July 2022 isn't in any source yet, though the meter shows export from January 2021.

### Huawei Solar with a battery
**Status (2026-12-24):** idea. The inverter's yield includes battery discharge, so solar = yield - discharge + charge:
needs a series worked out from several old ones.
