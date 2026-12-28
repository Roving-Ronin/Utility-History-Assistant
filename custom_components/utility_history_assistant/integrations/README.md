# The inverters and batteries it knows

How Utility History Assistant tells which old sensor was which meter. [`index.json`](index.json) lists every integration,
and each has its own file with where its source is, how its sensors are named and what each one measures. The
**Integrations** workflow checks them against their latest source every Monday.

Only inverter and battery integrations belong here, and services with their history (PVOutput). Clamps and plugs such as
Shelly and IoTaWatt have names their owner chose, so there's nothing to map: they come from the Energy dashboard.

A sensor is matched by its platform first, then by a listed name (`names`: `whole`), then by `hint`. If two integrations
fit equally, the first in the list is used.

## Each file

| Field | What it is | Kept by |
|---|---|---|
| `name`, `repository`, `branch`, `licence`, `notes` | Where its source is | hand |
| `platforms` | The integration's domains, as the entity registry has them | hand |
| `hint` | What its sensors' names look like, for a database without a registry | hand |
| `names` | `whole`: a listed name is the entity's whole name. `ending`: the device's name comes first | hand |
| `rules` | Patterns and the meter they mean, first match wins. `null`: not a whole-home meter | hand |
| `derived`, `copy` | Totals worked out from others; history copied from elsewhere. Used after real meters | hand |
| `read` | Which files to read, and how (the readers in `scripts/check_integrations.py`) | hand |
| `sensors` | Every energy sensor found, and its meter. A number inside a name is `n` | the check |
| `usually` | Right for most homes, not all: used at low confidence, after anything certain, and shown as "check it". `notes` says when it's wrong. Optional | hand |
| `gone` | Sensors no longer in the source. They stay, because old backups have them | the check |
| `undecided` | New sensors no rule covers | the check |
| `checked` | The commit and version it was last changed from | the check |

## What the check does

For each integration it fetches the latest commit, reads the files named in `read` as text (nothing is run), and
compares the energy sensors with the integration's file:

- **A new sensor** gets the meter the rules give it. If no rule covers it, it's `undecided`, never guessed.
- **A sensor that's gone** stays.
- **A meter already set** never changes.
- **If something's wrong** (files moved, a different domain, fewer than half the known sensors found), that integration is
  left as it was and the run fails, so someone looks.

When a sensor is added, gone, back or undecided, it runs the tests and opens a pull request with the files that changed, or updates the open one. Read it before merging: a wrong
meter means wrong totals. A new version with the same sensors changes nothing. To settle an undecided sensor, add a rule and run the script, or set its meter in `sensors` and
take it out of `undecided`.

```bash
python scripts/check_integrations.py                 # say what changed
python scripts/check_integrations.py --write         # and update their files
python scripts/check_integrations.py --only huawei   # just one
```

## Adding an integration

The [website's form](https://roving-ronin.github.io/Utility-History-Assistant/add.html) makes the file for you and opens it on GitHub. It also has
instructions to copy into Claude, which reads the source and writes the file; in Claude Code they're the
`add-integration` skill in this repository. By hand:

1. **Read its source**: how it names its energy sensors, and what each one measures. Never guess.
2. **Copy the closest file** and change it: [`sigenergy-modbus.json`](sigenergy-modbus.json) for sensors described in
   Python, [`energy-manager.json`](energy-manager.json) for YAML, [`goodwe.json`](goodwe.json) when the
   names are in a library. Set `sensors` to `{}`, `gone` and `undecided` to `[]`, and `checked` to `null`.
3. **List it** in `index.json`, with the same name and repository.
4. **Fill in its sensors**, and check every meter it gives:

   ```bash
   python scripts/check_integrations.py --write --only its-file-name
   ```

5. **Add a few of its sensors** to `tests/test_integrations.py`, and the integration to the main README's list if it's a
   common one. The tests check that the index and the files agree, and the website lists it by itself.

After editing a file by hand, `python scripts/check_integrations.py --tidy` lays it out the way the check does.
