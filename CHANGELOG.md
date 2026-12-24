# Changelog

Every release opens with a **TL;DR**: a handful of short bullets, rewritten as a whole
whenever an entry is added. Entries are direct: symptom, cause, fix, with the issue link and
credit where there is one.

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
