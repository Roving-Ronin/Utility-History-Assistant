# Changelog

Every release opens with a **TL;DR**: a handful of short bullets, rewritten as a whole
whenever an entry is added. Entries are direct: symptom, cause, fix, with the issue link and
credit where there is one.

## v0.1.0b12 (2026-12-25)

### TL;DR
- **Costs survive changing your Energy dashboard's sensors**: the earlier cost sensors are kept, and a total that restarted is
  put right

### Fixed
- **This Home Assistant's own costs were left out** after choosing another sensor in the Energy dashboard, if UHA knew the
  earlier one only by its name. An old instance's costs were used instead.
- **A total that started again at 0 is put right when history is added.** Home Assistant does this when a sensor goes back into
  the Energy dashboard after weeks, or was off for that long. It shows as one hour that takes away everything before it. The
  preview says when, and undo puts it back as it was.

## v0.1.0b11 (2026-12-25)

### TL;DR
- **Every sensor of a meter can get the whole history**: daily, weekly, monthly, yearly and lifetime, not only the one in your
  Energy dashboard
- **Old costs are added too**: grid import, export compensation, gas and water

### Added
- **Tick boxes for each meter's other sensors** in the preview. The same meter from the same integration, such as Sigenergy's
  daily and lifetime grid import, is ticked at first. Helpers and other copies whose amounts agree are offered. Those that
  don't agree, or no longer record, are listed with why.
- **Costs**: what your old Home Assistants recorded goes into the cost sensors your Energy dashboard uses now. They're the
  amounts worked out at the time, not what you were billed, and nothing is priced that wasn't.
- How many hourly rows will be written, as more sensors take longer and make the database bigger.

### Fixed
- When two instances ran side by side, costs came from the old one, though this Home Assistant had worked out its own. The cost
  sensors its Energy dashboard used before now come first.
- After adding history from a sensor whose meter was set by hand, the preview offered the same hours again.
- Costs recorded in "$" were left out beside others in "AUD". A symbol now means this Home Assistant's currency, where it can.

## v0.1.0b10 (2026-12-25)

### TL;DR
- **Each backup, database and Home Assistant has its own colour** in the timeline
- **A clearer preview and report**: they say which files aren't included, and the preview warns when several days would land
  in a single hour
- **This Home Assistant's own sensors** come before an old instance's for the hours both recorded
- **Adding history and undoing it twice** no longer stops it being added again

### Added
- **A colour for each source** in **How it fits together**: this Home Assistant, each backup or database, and your meter data. The
  list of files shows the same colours.
- A warning when days that nothing recorded would be written as one big hour, with when it was. Another backup often has them.
- A reminder to add old backups and meter data, when only this Home Assistant has been read.
- The report and the preview list files that aren't included: still being read, encrypted, or not readable. The report also
  says when only this Home Assistant is in it.
- A warning when history comes from a sensor UHA only guessed at from its name.
- How much is taken off where a sensor caught up after a gap, so the totals can be checked.

### Fixed
- **An old instance's sensor could replace this Home Assistant's own** for hours both recorded, such as Solar Analytics still
  running on an old instance beside Energy Manager here. Import and export went missing when the old one stopped counting.
- **Adding history, undoing it, and doing both again** left empty hours that were taken for real history, so it couldn't be
  added a third time.
- A meter with nothing to add showed 0 as its total.
- The report no longer calls UHA read-only.

## v0.1.0b9 (2026-12-25)

### TL;DR
- **Solar Analytics** sensors are recognised, so their solar, grid and battery history is matched without guessing

### Added
- **Solar Analytics**: its standard, 3-phase, advanced and battery packages. Its sensors for single loads, and those that
  split one meter by where the energy came from or went, aren't used as meters.

### Fixed
- The website shows a version for projects whose releases have a single number, such as v11.

## v0.1.0b8 (2026-12-25)

### TL;DR
- **Add your old history to this Home Assistant**: it goes into the sensors your Energy dashboard uses, so everything that
  reads them sees it. You see each month before and after first, and can undo it
- **Make a backup first**: this is the first version that changes anything
- **Electricity meter data** now comes before what an old Home Assistant recorded

### Added
- **Add it to this Home Assistant**, at the bottom of the page: what goes where, from which source, and every month's totals
  before and after. Nothing is written until you confirm.
- **Gaps are filled in**, and what a sensor caught up on after a gap is lowered to match, so nothing counts twice.
- **Undo**, and finishing or undoing a write that a restart interrupted.
- **Separate statistics** instead, for any meter.

### Changed
- For old history, electricity meter data is used before an old instance's sensors: it's what you were billed for. This Home
  Assistant's own dashboard sensors still come first.

### Fixed
- **Two sensors in the Energy dashboard that recorded the same thing** were added together when one of them had been frozen or
  off for a while.

## v0.1.0b7 (2026-12-25)

### TL;DR
- **Electricity meter data (NEM12, Australia)**: upload the file from your network or retailer to fill in grid import and
  export, and to check your sensors against the meter you're billed on
- **House use** isn't worked out any more for months with solar that nothing recorded
- **The website** lists meter data, and every integration's version

### Added
- **Electricity meter data**: NEM12 files with 5, 15 or 30-minute readings, and the detailed `.csv` some networks offer
  beside it. It fills in times none of your sensors recorded, and never replaces them. Hours the network estimated are
  counted in the report. Only the last 4 digits of the NMI are shown.
- **Compared with the electricity meter**: how far apart your grid sensors and the meter are.
- The website lists meter data beside the integrations, with how to get it.
- The website shows a version for every integration, from its GitHub releases when its files don't have one, and a
  bigger logo.

### Fixed
- **House use before solar history starts** came out too low when energy was sold to the grid. Those months now say solar
  is missing.

## v0.1.0b6 (2026-12-25)

### TL;DR
- **Two inverters are added together**: only one of them was counted
- **Separate sensors for each tariff** are treated as the one meter they are
- **Sigenergy's cloud sensors** are recognised, and a battery module is no longer taken for the whole battery

### Added
- **Sigenergy mySigen Cloud**: it leaves the whole-home readings to Sigenergy Local Modbus, so its battery module totals are
  recognised and left out.

### Changed
- A stretch where a sensor was frozen is filled in from another one that did record it, such as another instance's.
- The report counts sensors that measure part of the home, such as one for each solar panel, instead of listing them.

### Fixed
- **Two inverters, or batteries**: the same sensor of each one was taken for a copy when the amounts differed. They're
  added together now, unless another sensor already has the total.
- **A sensor for each tariff**: one that doesn't move at weekends made those days count as incomplete, and each was
  compared with the whole meter. They're treated as one meter.
- **Helpers that outlive their meter** keep recording the same total for months. That's left out, so it can't hide what
  another instance recorded.
- **Costs whose running total started again** after an outage were read as money back.
- **sigenergy2mqtt's cloud option**: each battery module's total discharge was taken for the whole battery's.

## v0.1.0b5 (2026-12-25)

### TL;DR
- **Fronius and Growatt** are recognised
- **Fewer false alarms** about two sensors that disagree

### Added
- **Fronius**: Home Assistant's own integration, and Fronius Modbus.
- **Growatt**: Home Assistant's own integration, Growatt Modbus and Growatt Local Modbus.
- **"Usually this: check it"**: some sensors are the right meter in most homes only. Fronius's and Growatt's energy output
  is solar without a battery, and includes what the battery gave with one. These are used after anything more certain.

### Changed
- The website lists Sigenergy first, then the rest by name.

### Fixed
- **Two sensors that agree were said to differ** after an outage: a lifetime counter catches up in one hour, and a daily
  total can't. That hour is left out when they're compared.
- **Grid import that went backwards at midnight** in some old histories, when the new day had already started counting by
  the end of the hour.

## v0.1.0b4 (2026-12-25)

### TL;DR
- **Old Home Assistants that were off for a while now read correctly**: no more huge negative totals
- **More inverters and batteries**: Sungrow, Deye and others on Solarman, FoxESS, AlphaESS, GoodWe and Tesla Powerwall

### Added
- **Sungrow Modbus**, **Solarman** (Deye, Sunsynk, Sofar, Solis, Afore, KStar and more), **FoxESS** Modbus and Cloud,
  **AlphaESS**, **GoodWe** and **Tesla Powerwall**: what each of their energy sensors measures, checked every week.

### Changed
- The list of integrations is for inverters, batteries and PVOutput. Shelly and IoTaWatt, whose circuits have your names,
  are still read as before. Integrations that count other sensors again are still left out.

### Fixed
- **A running total that started again from zero**: Home Assistant does this when it's switched on after being off for
  longer than it keeps recent statistics (about ten days), as an old instance often is. It was read as minus everything
  recorded before. It's now counted on from there, and shown under Things to check.
- **Daily sensors that cancelled themselves out**: some versions of an integration didn't say their daily totals start
  again each day, so Home Assistant subtracted each day at midnight. Each day's use is now kept.

## v0.1.0b3 (2026-12-25)

### TL;DR
- **Energy Manager's sensors are recognised**, for Sigenergy, Sungrow, SolarEdge and AlphaESS systems
- **Each integration it knows has its own file, checked every week** against the integration's latest source

### Added
- **Energy Manager**: its inverter readings, energy totals and daily, monthly and yearly meters are matched by their exact
  names, and shown as Energy Manager instead of "Integration unknown". The inverter's own counters are used first;
  totals worked out from power readings fill in where there's nothing else (Energy Manager's grid import and export).
- **A file for each integration it knows**, in `integrations/`: where its source is, and what every energy sensor of its
  measures. A weekly check reads their latest source and opens a pull request with what's new. The folder's README says
  how to add one.
- **Huawei Solar's other devices**: EMMA and SmartLogger, besides the inverter, meter and battery.
- **IoTaWatt and Shelly** are named as such. What a circuit measures comes from the Energy dashboard, or from you.
- sigenergy2mqtt's EV charging, self-consumption, yesterday's totals and single solar strings are no longer taken for
  whole-home meters.
- A total worked out from other sensors is left out when its amounts don't match the meter's.

## v0.1.0b2 (2026-12-25)

### TL;DR
- Fixes from the first real household's history: **wrong totals from counters that glitch**, and sensors matched that
  weren't meters
- **PVOutput history** read back by PVOutput Uploader now counts as solar, so it fills in years before Home Assistant
- The report and *Things to check* are far shorter: only what affects the result

### Fixed
- **Impossible amounts are left out.** A lifetime counter that drops and comes back makes Home Assistant add its whole
  reading again, thousands of kWh in an hour. Those hours are now left out, listed, and filled in from another sensor.
- **Energy counted twice after a gap**: when a second sensor filled a gap, the first one's catch-up afterwards was added
  as well.
- **Sensors that aren't the meter** are no longer matched: Home Energy Advisor's per-device sensors, single phases,
  battery modules, 5-minute, 15-minute and hourly helpers, and battery flows *to* the grid or home taken for charging.
  A sensor guessed from its name is dropped when its amounts don't match the meter's.
- Daily, monthly and yearly totals starting again are no longer listed as problems.

### Added
- **Frozen sensors**: a total that doesn't change for two days or more is shown, with what was recorded when it moved
  again. Those days are left out of the house use.

## v0.1.0b1 (2026-12-25)

### TL;DR
- First beta: a **Utility History** page in the sidebar that shows what your old backups, databases and this Home
  Assistant hold, joined into one timeline per meter
- It only reads. **Importing and merging come later**: nothing changes your history yet

### Added
- **Sources**: upload backups (`.tar`, encrypted or not) and `home-assistant_v2.db` files, pick one from the share,
  media or backups folder, or read this Home Assistant. Uploads are deleted once read; keys aren't kept.
- **One timeline per meter** (solar, grid, battery, gas, water, costs) across every source, with gaps shown. Sensors are
  matched from the Energy dashboard's settings, then Huawei Solar and Sigenergy sensors, then names.
- **Things to check**: gaps, counter resets, totals that went backwards, unlikely amounts, and the same energy recorded
  by two sensors.
- **By month**: each meter's totals, and the house use they add up to, which shows up a wrongly matched sensor.
- **Corrections**: change what a sensor measured, or leave it out, and the result updates.
- **Download the report** as text.
