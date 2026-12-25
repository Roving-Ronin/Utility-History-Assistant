<p align="center"><img src="images/brand/readme-banner.jpg" alt="Utility History Assistant: Migrate &amp; Merge Utility Data in Home Assistant by Roving-Ronin" width="100%"></p>

[![Marketplace][marketplace-badge]][marketplace-url]
[![release][release-badge]][release-url]
[![downloads][downloads-badge]][release-url]
[![stars][repo-stars-badge]][repo-url]
[![license][license-badge]][license-url]
[![installs][installs-badge]][installs-url]

[![maintained][maintained-badge]][commits-url]
[![activity][activity-badge]][commits-url]
[![Validate][validate-badge]][validate-url]
[![Tests][tests-badge]][tests-url]
[![Buy Me a Coffee][bmac-badge]][bmac-url]

___

> [!WARNING]
> **Early beta.** It can now add your old history to this Home Assistant. **Make a backup first**, with its history. It
> shows what would change before it changes anything, and you can undo it.

A Home Assistant custom integration to export, import, migrate and merge your energy, solar, battery, gas and water
history. It's for when you move to a new Home Assistant, replace an inverter, or have years of history sitting in old
instances, backups and databases.

**[Website](https://roving-ronin.github.io/Utility-History-Assistant/)**: check whether your old sensors are recognised, see
the integrations it knows, and add yours.

## What it does now

Install it, then go to **Settings → Devices & services → Add integration → Utility History Assistant**. It adds a
**Utility History** page to the sidebar, for administrators:

1. **Add your sources**: upload backups or databases from your old Home Assistants, and read this one. In Australia you
   can add [your electricity meter's own data](#electricity-meter-data-nem12-australia) too. For a file too big
   to upload, copy it to the `share` or `media` folder and pick it from there.
2. **See how they fit together**: one line per meter, whichever sensors and integrations recorded it, with the gaps.
3. **Look at the things to check**, and the totals by month.
4. **Correct any sensor** matched to the wrong meter. The rest updates.
5. **Add it to this Home Assistant**: see every month's totals before and after, then confirm. [How that works](#adding-the-history).

Uploads are deleted once they've been read, encryption keys aren't kept, and results are gone after a restart. Backups
need free disk space for the database inside them. Old instances that used MariaDB or PostgreSQL can't be read from a
backup yet.

**Starting an old Home Assistant to back it up?** Disconnect it from your devices first (for a virtual machine, a
host-only network), so it can't run its automations or record from your meters.

## Inverters and batteries it recognises

| Make | Integrations |
|---|---|
| AlphaESS | [homeassistant-alphaESS](https://github.com/CharlesGillanders/homeassistant-alphaESS), Energy Manager |
| Deye, Sunsynk, Sofar, Solis, Afore, KStar and more | [ha-solarman](https://github.com/davidrapan/ha-solarman), and the [original Solarman](https://github.com/StephanJoubert/home_assistant_solarman) |
| FoxESS | [FoxESS Modbus](https://github.com/nathanmarlor/foxess_modbus), [FoxESS Cloud](https://github.com/macxq/foxess-ha) |
| Fronius | [Home Assistant's own](https://www.home-assistant.io/integrations/fronius/), [Fronius Modbus](https://github.com/callifo/fronius_modbus) |
| GoodWe | [Home Assistant's own](https://www.home-assistant.io/integrations/goodwe/), and [mletenay's](https://github.com/mletenay/home-assistant-goodwe-inverter) |
| Growatt | [Home Assistant's own](https://www.home-assistant.io/integrations/growatt_server/), [Growatt Modbus](https://github.com/0xAHA/Growatt_ModbusTCP), [Growatt Local Modbus](https://github.com/WouterTuinstra/Homeassistant-Growatt-Local-Modbus) |
| Huawei and iStore | [Huawei Solar (WLCRS)](https://github.com/wlcrs/huawei_solar) |
| Sigenergy | [Sigenergy Local Modbus](https://github.com/TypQxQ/Sigenergy-Local-Modbus), [mySigen Cloud](https://github.com/TypQxQ/Sigenergy-Local-Modbus-mySigen), [sigenergy2mqtt](https://github.com/seud0nym/sigenergy2mqtt), Energy Manager |
| SolarEdge | Energy Manager |
| Sungrow | [Sungrow Modbus](https://github.com/mkaiser/Sungrow-SHx-Inverter-Modbus-Home-Assistant), Energy Manager |
| Tesla Powerwall | [Home Assistant's own](https://www.home-assistant.io/integrations/powerwall/) |

It also recognises [Solar Analytics](https://github.com/PeterH24x7/-Solar-Analytics-integration-for-Home-Assistant-Energy-monitoring)'s sensors, and reads history that [PVOutput Uploader](https://github.com/darek-margas/ha-pvoutput-uploader) brought back from
PVOutput. Energy Manager is [this project](https://github.com/ha-energymanager/ha-energymanager).

Anything else works too, clamps, plugs and smart meters included: its meters come from the Energy dashboard's settings, then from their names, and you can
correct them. Each project's source is checked every week for new sensors.

**[See them all on the website][site-url]**, with their sensors and when they were last checked. You can also paste your old
sensors' names there to see what's recognised, before installing anything.

**Yours isn't there?** [Let Claude read its source, or fill in the form][add-url], or make its file
[by hand][integrations-url].

## Adding the history

The older history goes into **the sensors your Energy dashboard uses**. The dashboard shows it straight away, and so does
anything else that reads those sensors' history.

**A meter's other sensors can have it too**: daily, weekly, monthly, yearly and lifetime. Tick the ones you want in the
preview. Your Energy dashboard counts only the sensors it's set to use, so nothing is counted twice.

- **What your sensors recorded themselves stays the same.** History goes in front of it, and into gaps nothing here
  recorded. When a sensor caught up after a gap, that jump is lowered by what now fills the gap.
- **A total that started again at 0 is put right.** Home Assistant does that after a sensor was away for weeks, and it shows as
  one hour that takes away everything before it. The preview says when.
- **Current readings don't change**, only history. A lifetime total on a card stays as it is.
- **Undo** puts the totals back as they were. Home Assistant can't delete single hours, so the added ones stay as zeros.
- **Interrupted?** After a restart in the middle of it, the page offers to finish or undo it.
- **Costs are added as they were recorded**, not as you were billed. Use without a recorded cost isn't priced.
- **If you change your dashboard's sensors later**, the history stays with the ones you added it to.

You can choose **Separate statistics** for a meter instead, for old hardware you want shown on its own. Add them to the
Energy dashboard yourself afterwards. Other integrations usually can't read them.

## Electricity meter data (NEM12, Australia)

Your electricity network (DNSP) or retailer can give you the readings from the meter you're billed on. Upload the file on
the Utility History page, and it:

- fills in **grid import and export** for times this Home Assistant didn't record. It comes before an old instance's
  sensors, since it's what you were billed for
- checks what your sensors recorded, and shows how far apart they are

It reads **NEM12** files (5, 15 or 30-minute readings), and the detailed `.csv` some networks offer beside it. Controlled
load is added to grid import. Solar, battery and house use aren't in this data: the meter only sees what crosses the grid
connection.

Many networks and retailers have an online form or a download in your account. **Ask soon**: it often goes back only about
two years. **Never post the file publicly**: it holds your NMI, and shows when you're home.

## What it's being built to do

- **Read old history** from Home Assistant backups (encrypted ones too), `home-assistant_v2.db` files and electricity
  meter data, without changing them
- **Match old sensors to meters**: solar, grid import and export, battery, gas and water, even when the integration or
  the hardware changed along the way
- **Join the pieces** without false spikes, or the same energy counted twice, and add them to your sensors
- **Show you the result first**: totals before and after, gaps and overlaps, before anything is imported
- **Export** to a file you can keep or load into another instance

It works with Home Assistant's long-term statistics, which are hourly and are what the Energy dashboard shows. Detailed
state history can't be brought across.

## Related projects

- [Utility Tariff Assistant][uta-url]: electricity, gas and water plans and prices
- [Utility Bill Assistant][uba-url]: bills, costs, and solar and battery savings

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). **Never post a backup, database, meter data file or encryption key in an issue**: they hold
passwords and your household's history.

## Licence

Copyright (C) 2026 Roving Ronin. Dual licensed:

- **[AGPL-3.0](LICENSE)**: free to use, change and share. If you pass on a changed version, or let others use one over a
  network, you must offer its source under the same licence.
- **[Commercial](COMMERCIAL-LICENSE.md)**: for use the AGPL doesn't suit, such as in a closed-source product.

<!-- Badges -->
[bmac-badge]: https://img.shields.io/badge/Buy%20Me%20a%20Coffee-support-FFDD00?style=flat-square&logo=buymeacoffee&logoColor=black
[marketplace-badge]: https://img.shields.io/badge/Marketplace%20-%20Custom-orange?style=flat-square
[release-badge]: https://img.shields.io/github/v/release/Roving-Ronin/Utility-History-Assistant?style=flat-square&color=blue&label=Release
[downloads-badge]: https://img.shields.io/github/downloads/Roving-Ronin/Utility-History-Assistant/total?style=flat-square&label=Downloads
[installs-badge]: https://img.shields.io/badge/dynamic/json?color=41BDF5&logo=home-assistant&label=integration%20usage&suffix=%20installs&cacheSeconds=15600&url=https://analytics.home-assistant.io/custom_integrations.json&query=$.utility_history_assistant.total&style=flat-square
[maintained-badge]: https://img.shields.io/badge/Maintained-yes-brightgreen?style=flat-square
[activity-badge]: https://img.shields.io/github/commit-activity/y/Roving-Ronin/Utility-History-Assistant?style=flat-square&label=Commit%20Activity
[license-badge]: https://img.shields.io/badge/License-AGPL--3.0%20or%20commercial-blue?style=flat-square
[repo-stars-badge]: https://img.shields.io/github/stars/Roving-Ronin/Utility-History-Assistant?style=flat-square&logo=github&label=Repo%20Stars
[validate-badge]: https://img.shields.io/github/actions/workflow/status/Roving-Ronin/Utility-History-Assistant/validate.yaml?branch=main&label=Validate&style=flat-square
[tests-badge]: https://img.shields.io/github/actions/workflow/status/Roving-Ronin/Utility-History-Assistant/tests.yaml?branch=main&label=Tests&style=flat-square

<!-- Links -->
[marketplace-url]: https://my.home-assistant.io/redirect/marketplace_repository/?owner=Roving-Ronin&repository=Utility-History-Assistant&category=integration
[repo-url]: https://github.com/Roving-Ronin/Utility-History-Assistant
[release-url]: https://github.com/Roving-Ronin/Utility-History-Assistant/releases
[installs-url]: https://analytics.home-assistant.io/custom_integrations.json
[commits-url]: https://github.com/Roving-Ronin/Utility-History-Assistant/commits/main
[validate-url]: https://github.com/Roving-Ronin/Utility-History-Assistant/actions/workflows/validate.yaml
[tests-url]: https://github.com/Roving-Ronin/Utility-History-Assistant/actions/workflows/tests.yaml
[license-url]: https://github.com/Roving-Ronin/Utility-History-Assistant/blob/main/COMMERCIAL-LICENSE.md
[uba-url]: https://github.com/Roving-Ronin/Utility-Bill-Assistant
[site-url]: https://roving-ronin.github.io/Utility-History-Assistant/
[add-url]: https://roving-ronin.github.io/Utility-History-Assistant/add.html
[integrations-url]: custom_components/utility_history_assistant/integrations/README.md
[uta-url]: https://github.com/Roving-Ronin/Utility-Tariff-Assistant
[bmac-url]: https://www.buymeacoffee.com/rovingronin
