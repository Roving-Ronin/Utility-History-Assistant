# CLAUDE.md

Guidance for Claude Code when working in this repository. This file holds the rules and traps;
the README explains features to users.

**Start of a session: read `CLAUDE-TODO.md`.** It holds planned and waiting work, the design for each, and what was
decided against and why. Update it as items move (dated status lines); remove an item once it's released.

## Project

Utility History Assistant (UHA) is a Home Assistant custom integration
(`custom_components/utility_history_assistant`) to export, import, migrate and merge energy, solar, battery, gas and
water history between instances, backups and old databases.

**Status (2026-12-25)**: a sidebar page reads backups, databases, electricity meter data and this Home Assistant, shows how
the history joins up, and adds it to the Energy dashboard's sensors, with a preview and undo. Export isn't built.

## Licence: AGPL-3.0-only, or commercial (maintainer 2026-12-24)
- `LICENSE` is the unmodified AGPL text (GitHub and HACS detect it: never edit it). `COMMERCIAL-LICENSE.md` explains the
  commercial option; `CONTRIBUTING.md` has the contributor grant that makes it possible.
- Every source file starts with the copyright line and
  `SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial` (a test checks).
- **Third-party code**: MIT, BSD and Apache-2.0 only, with credit in the file and the README. Never anyone else's GPL or
  AGPL code: it couldn't be offered commercially.
- **The maintainer's other repos**: UTA and BatteryLedger are GPL-3.0, UBA and UTE are MIT. He can relicense what he
  wrote; ask before copying, and check that no one else wrote part of it. Nothing from here goes into those repos
  without asking either.
- Reading another integration's entities, statistics or registry entries at runtime is fine.

## Where it sits
- Utility Tariff Assistant (UTA) provides tariffs, Utility Bill Assistant (UBA) counts use, bills and savings, and UHA
  brings past history into Home Assistant's statistics. No pricing or bills here.
- UHA has no contract with UTA or UBA yet. If one is added, list it in both repos' CLAUDE.md.

## Layout

| Path | Role |
|---|---|
| `engine/` | Pure Python, no Home Assistant imports. `model.py` (sources, series, units, roles), `reading.py` (backups, databases, `add_statistics`), `matching.py` (integration profiles, `assign_roles`), `joining.py` (`build_timelines`, `balance`), `report.py` (text report, the page's data) |
| `engine/meterdata.py` | Electricity meter data: NEM12, and the table with an Interval column. Gives a source with `meter` set, and series with `Series.meter` |
| `integrations/` | What's known about other integrations: `index.json` lists them, then a file each (source, rules, sensors). `README.md` says how to add one |
| `engine/writing.py` | What to write: `make_plan` (every hourly total after and before, for a sensor or for separate statistics) and `steps` (what turns the rows there now into those totals) |
| `writer.py` | Writes and undoes plans through the recorder, saves what's needed first (`.storage/utility_history_assistant.write*`), and reads back to check |
| `runtime.py` | `History`: the sources on the page (`Item`), background reading one at a time, the user's choices, the result. In memory only. Reads this Home Assistant through the recorder, so any database works |
| `api.py` | Websocket commands (`subscribe` sends the whole state on every change) and the upload address. All `require_admin` |
| `frontend/utility-history-panel.js` | The page: a plain custom element. Text from files goes in as text nodes (`h()`), never HTML |
| `config_flow.py` | One confirmation; `single_config_entry` in the manifest |
| `brand/`, `images/brand/` | The maintainer's logo (`logo-source.jpg`), and what `scripts/build_brand.py <jpg> <brand folder>` makes from it: icons, light and dark logos, the README banner (1800 x 756, as UTA and UBA) |
| `tests/made_up.py` | Made-up history with known totals: Huawei, a gap, Sigenergy with renamed sensors, Energy Manager beside it, an outage, a meter swap |
| `tests/test_repo.py` | The issue validator matches the forms; licence headers; no names left from UBA |

## The weekly check of other integrations
`integrations.yaml` (Mondays) runs `scripts/check_integrations.py --write` and opens or updates one PR, with only the files that changed, from the
`integrations-update` branch. Only a sensor added, gone, back or undecided (or one a new rule settles) changes a file, never a new
version alone (maintainer 2026-12-28). Where its sensors aren't read, the website says a new version is waiting, until someone
looks and runs it with `--only NAME --write`. It never runs their code, never changes a role already set, never drops a sensor that's gone
(old backups have it), and leaves an integration alone when under half its known sensors are found. The PR isn't a
release: its sensors go out with the next one. It needs **Settings → Actions → General → Allow GitHub Actions to create
and approve pull requests**; without it the branch is pushed and the run says how to open the PR.

## The website (GitHub Pages)
`site/` (plain HTML, CSS and JavaScript, no build tools) and `scripts/build_site.py`, which adds `data.json`: the
integrations, and how each compares with its latest source. `pages.yaml` publishes it when any of it changes on main, and
every Monday. `site/match.js` repeats `engine/matching.py` in the browser: change both (`tests/test_site.py` compares
them, with Node.js). The site also offers `.claude/skills/add-integration/SKILL.md` to
copy into Claude: keep it right when the file format or the check changes (tests check its examples). Text goes in through `h()`, never as HTML. Nothing a visitor types leaves the browser, until they
open the file they made on GitHub.

## Commands

```bash
uv venv -p 3.14 && . .venv/bin/activate
uv pip install -r requirements_test.txt
python scripts/check_integrations.py     # what changed in the integrations it knows (--write to update their files)
python scripts/build_site.py --out _site && python -m http.server -d _site   # the website
python -m pytest -q                      # tests/ (real in-process Home Assistant, no network)
uv pip install ruff && ruff check .      # lint incl. security rules (ruff.toml)
uv pip install zizmor actionlint-py && zizmor . && actionlint   # workflow security + syntax
```

**Minimum Home Assistant** (`hacs.json`): 2026.11.0, as UTA and UBA. Test on Python 3.14, as the workflows do: on older
versions pip installs an older Home Assistant.

CI on every push and PR: Tests (Ruff, pytest), Security (zizmor, actionlint, CodeQL for actions, python and javascript-typescript), hassfest
and the HACS validator. PRs also run Pull Requests (compile, strings = en.json, `engine/` has no HA imports, manifest).

## Rules

- **Old data is never written to.** Backups and databases are opened read-only, or from a scratch copy.
- **Never write to Home Assistant's own database directly**: go through the recorder's import functions. No statistics
  are changed without a preview the user confirms.
- **Old history goes into the Energy dashboard's sensors** (maintainer 2026-12-25): the dashboard can show external statistics,
  but other integrations read `sensor.` ones. Separate statistics are a choice for each meter.
- **Writing**: old rows count up from 0, and everything after is shifted with `async_adjust_statistics`. Never start with a
  negative sum: Home Assistant counts a statistic's first row from zero. Shifting also moves the 5-minute statistics, which it
  carries on from. Shifts first, then rows with their final totals, so both can be repeated (`steps`).
- **One history fits all of a meter's sensors** (maintainer 2026-12-25): daily, weekly and lifetime ones have the same hourly
  running total. `others` finds them, `fill` works out what each is missing. Only one of the dashboard's sensors for a meter
  gets it, never a sensor that's only part of the meter. Ticked at first: the same integration's own. Others are offered.
- **Costs are joined as recorded**, never worked out from kWh: pricing is for UTA and UBA. No separate statistics for them.
- **Undo leaves hours with no change**: single rows can't be deleted. They're remembered (`Writer.blank`) and not read as history.
- **A target's total that restarted is repaired** (`Series.restarts`), as adding history around it would keep an hour that takes
  everything before it away. It's the only thing a sensor recorded itself that's changed, and the preview says so.
- **Never add what another of the dashboard's sensors already has**: the dashboard adds them all up.
- Statistics metadata always sets `mean_type` and `unit_class` (Home Assistant 2026.11 dropped the fallback).
- Read a database by the columns it has, never by its schema version: `start` text (2021-2022) or `start_ts` (2023 on).
- **Real counters glitch** (maintainer's own history, 2026-12-25): impossible hours are left out of a series (`spikes`),
  frozen totals are noted (`stuck`), and a catch-up after a gap another sensor filled isn't counted twice
  (`after_gaps`). `tests/test_real_shapes.py` has all of these with known totals.
- **A sum that falls isn't always energy going back** (`after_reset`): Home Assistant starts a sum again at 0 when it has no
  short-term statistics left to carry on from (off for longer than `purge_keep_days`), and a `total` sensor without
  `last_reset` has each day subtracted at midnight. By the end of that hour it can already have counted some of the new
  day, so at midnight a daily total needn't be near zero.
- **Two sensors are compared without the hours after a gap**: a lifetime counter catches up there, a daily one can't.
- **A meter can be several sensors** (`joining.Meter`): one for each tariff in the Energy dashboard, or the same sensor of
  the same integration for each inverter (`Series.sensor`). They're put together within an instance first, then compared,
  frozen and joined as one.
- **Hours after a sensor's last change are left out** (`cut_tail`): a utility meter helper goes on for months after its
  source is gone, and its zeros would hide what the next instance recorded.
- The first row of a running total counts from zero, as Home Assistant's own `change` does.
- Names from inside an archive are never used as paths. Backup keys are never stored or logged. Uploads are deleted once
  read, and only files the page listed can be opened from this system's folders.
- **AEMO names directions from the market's side** (NMI Procedure, 6.2): register E ("Export") is what the home bought, so
  grid **import**; B ("Import") is what it sold, so grid **export**. D and A are averages used in their place, C and F
  repeat the master, N is a net and can't be split. E1 and E2 (often controlled load) add up.
- **Meter data is in market time**: UTC+10 all year in every NEM state, UTC+8 in Western Australia, never daylight saving.
  In NEM12 the first value of a day starts at midnight; the plain table gives the time each interval **ended**.
- **Which source supplies an hour** (`rank`): the user's choice, this Home Assistant's dashboard sensors, meter data (it's what
  was billed: maintainer 2026-12-25), then other instances' dashboard sensors, this Home Assistant's other known sensors, and other
  instances' other sensors. A cost sensor Home Assistant made here (`energy`) was in its dashboard once, so it counts as one of its
  dashboard's, even when its meter is only known by name. The whole NMI is never shown: only its last 4 digits, in file names too.
- **Export with no solar recorded** means the solar history is missing, so house use isn't worked out for that month.
- **`engine/` never imports Home Assistant** (the Pull Requests workflow checks).
- **No file I/O on the event loop**: use `hass.async_add_executor_job`; database reads and writes on the recorder's
  executor.
- `dt_util` for times in the integration. Step through time in UTC; show it in local time.
- **What's known about other integrations is data**: `integrations/`, a file each, listed in `index.json` (see
  its README), not code. **Inverters and
  batteries only, and services that measure or hold a whole solar home: PVOutput and Solar Analytics** (maintainer 2026-12-25): no clamps, plugs or calculators. Integrations that count other
  sensors again are skipped by `NOT_METERS` in `matching.py`. Rules go in only with the integration's source read: never guess one. The weekly check never guesses either: `undecided`.
  `usually` marks a meter that depends on the home (a battery, where the meter sits): low confidence, and why in `notes`.
  Names are facts, but Energy Manager is GPL-2.0: never copy its YAML or code here.
- **Test data is made up.** No real backup, database, key or household history in the repo, in issues or in PRs.
- Wording goes in `strings.json`; copy it to `translations/en.json` (the Pull Requests workflow checks).

## Releases and changelog
- **A PR titled `vX.Y.Z: …` releases `vX.Y.Z` when it's merged** (Auto Release), with its CHANGELOG section as the
  notes. Never put a version at the start of a PR that isn't a release. `[skip release]` in a PR's title, or on a
  line of its own in the description, stops it releasing. **Don't write the marker in a release PR's description**
  at all (say "the skip marker" instead). To release after a skip: Actions → Auto Release → Run workflow.
- Release writes the version into `manifest.json`, attaches `utility_history_assistant.zip` and commits the version
  back. Don't edit the manifest version by hand.
- `CHANGELOG.md`: every release opens with a `### TL;DR`, rewritten as a whole when entries are added. Head a
  release's section `## vX.Y.Z (YYYY-MM-DD)` with the date it's prepared.

## Workflow security
- Never put `${{ ... }}` expressions inside `run:` scripts: pass them through `env:` and use `"$VAR"`.
  Issue titles, bodies and comments are attacker-controlled; read them only in `github-script` or via `env:`.
- `permissions: {}` (or `contents: read`) at workflow level; grant each job only what it needs.
- `actions/checkout` with `persist-credentials: false`, unless the job pushes with git.
- Actions are pinned by tag (`.github/zizmor.yml`), kept current by Dependabot.

## Repo conventions
- Issue templates use GitHub's default labels (`bug`, `enhancement`, `question`); the issue validator's
  `TEMPLATES` must list every template's headings (a test checks), or its issues get closed.
- Changes that only touch `CLAUDE-TODO.md` go straight to main, no PR.
- Never commit or push without the maintainer's explicit approval.
