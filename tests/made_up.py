"""Made-up history: Huawei solar, a three week gap, then Sigenergy, then Energy Manager beside it.

Also a battery outage, a gas meter swap, and an integration that renamed its grid sensors. No real household's data.
"""

import io
import json
import math
import random
import sqlite3
import tarfile
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Australia/Sydney")


def H(y, m, d, h=0):
    return int(datetime(y, m, d, h, tzinfo=TZ).timestamp()) // 3600


def make_db(path, schema, series):
    if path.exists():
        path.unlink()
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE schema_changes (change_id INTEGER PRIMARY KEY, schema_version INTEGER, changed DATETIME)")
    con.execute("INSERT INTO schema_changes VALUES (1,?,'2021-01-01')", (schema,))
    extra = ", unit_class VARCHAR(255), mean_type SMALLINT NOT NULL DEFAULT 0" if schema >= 53 else ""
    con.execute(
        f"CREATE TABLE statistics_meta (id INTEGER PRIMARY KEY, statistic_id VARCHAR(255), source VARCHAR(32), unit_of_measurement VARCHAR(255), has_mean BOOLEAN, has_sum BOOLEAN, name VARCHAR(255){extra})"
    )
    ts = ", created_ts FLOAT, start_ts FLOAT, last_reset_ts FLOAT" if schema >= 34 else ""
    con.execute(
        f"CREATE TABLE statistics (id INTEGER PRIMARY KEY, created DATETIME, metadata_id INTEGER, start DATETIME, mean FLOAT, min FLOAT, max FLOAT, last_reset DATETIME, state FLOAT, sum FLOAT{ts})"
    )
    # As Home Assistant's: without it, every sensor reads the whole table
    column = "start_ts" if schema >= 34 else "start"
    con.execute(f"CREATE UNIQUE INDEX ix_statistics_statistic_id_{column} ON statistics (metadata_id, {column})")
    for i, (sid, unit, rows, has_sum) in enumerate(series, 1):
        con.execute(
            "INSERT INTO statistics_meta (id,statistic_id,source,unit_of_measurement,has_mean,has_sum) VALUES (?,?,?,?,?,?)",
            (i, sid, "recorder", unit, not has_sum, has_sum),
        )
        for t, state, total in rows:
            if schema >= 34:
                con.execute(
                    "INSERT INTO statistics (metadata_id,start_ts,state,sum) VALUES (?,?,?,?)",
                    (i, t * 3600.0, state, total),
                )
            else:
                con.execute(
                    "INSERT INTO statistics (metadata_id,start,state,sum) VALUES (?,?,?,?)",
                    (i, datetime.fromtimestamp(t * 3600, UTC).strftime("%Y-%m-%d %H:%M:%S.%f"), state, total),
                )
    con.commit()
    con.close()


def counter(use, state0=0.0, scale=1.0):
    total = 0.0
    out = []
    for h in sorted(use):
        total += use[h]
        out.append((h, (state0 + total) * scale, total * scale))
    return out


rnd = random.Random(1)  # noqa: S311 the same made-up history every run
S0, HUA_END, SIG, V27, EM, END = (
    H(2024, 10, 1),
    H(2025, 6, 27, 12),
    H(2025, 7, 18, 10),
    H(2025, 10, 15),
    H(2026, 6, 1),
    H(2026, 12, 24),
)
truth = {k: {} for k in "solar import export charge discharge gas".split()}
for h in range(S0, END):
    lt = datetime.fromtimestamp(h * 3600, TZ).hour
    sun = max(0, math.sin((lt - 6) / 12 * math.pi)) if 6 <= lt <= 18 else 0
    load = 1.0 + rnd.random()
    pv = c = d = 0.0
    if h < HUA_END:
        pv = 5 * sun * rnd.uniform(0.4, 1)
    elif h >= SIG:
        pv = 12 * sun * rnd.uniform(0.4, 1)
        c = min(max(pv - load, 0), 4)
        d = min(load, 1.2) if not sun else 0
    net = load + c - pv - d
    truth["solar"][h] = pv
    truth["charge"][h] = c
    truth["discharge"][h] = d
    truth["import"][h] = max(net, 0)
    truth["export"][h] = max(-net, 0)
    truth["gas"][h] = 0.1 * rnd.random()


def cut(role, a, b, night=True):
    return {
        h: u
        for h, u in truth[role].items()
        if a <= h < b and (night or 6 <= datetime.fromtimestamp(h * 3600, TZ).hour <= 18)
    }


def tot(d):
    return sum(d.values())


hua = [
    ("sensor.inverter_total_yield", "kWh", counter(cut("solar", S0, HUA_END, False)), 1),
    ("sensor.inverter_daily_yield", "kWh", counter(cut("solar", S0, HUA_END, False)), 1),
    ("sensor.power_meter_consumption", "kWh", counter(cut("import", S0, HUA_END)), 1),
    ("sensor.power_meter_exported", "kWh", counter(cut("export", S0, HUA_END)), 1),
    (
        "sensor.power_meter_consumption_cost",
        "AUD",
        counter({h: u * 0.3 for h, u in cut("import", S0, HUA_END).items()}),
        1,
    ),
    ("sensor.lounge_temperature", "°C", [(S0, 20, None)], 0),
]
P = "sensor.sigen_plant_"
names = {
    "solar": "total_pv_generation",
    "import": "total_imported_energy",
    "export": "total_exported_energy",
    "charge": "total_charged_energy_of_the_ess",
    "discharge": "total_discharged_energy_of_the_ess",
}
old27 = {"import": "accumulated_grid_import_energy", "export": "accumulated_grid_export_energy"}
sig = []
for r, n in names.items():
    start = V27 if r in old27 else SIG
    if r in old27:
        sig.append((P + old27[r], "kWh", counter(cut(r, SIG, V27)), 1))
    sig.append((P + n, "kWh", counter(cut(r, start, END), 500 if r in old27 else 0), 1))
# battery charge counter outage: 3 days, catch-up lands in the first hour back
g0, g1 = H(2026, 2, 10), H(2026, 2, 13)
u = cut("charge", SIG, END)
lump = sum(u[h] for h in range(g0, g1))
[u.pop(h) for h in range(g0, g1)]
u[g1] += lump
sig = [(s, a, counter(u) if s == P + names["charge"] else r, x) for s, a, r, x in sig]
em = {"solar": "em_solar_energy", "import": "em_grid_import_energy", "export": "em_grid_export_energy"}
emser = [("sensor." + n, "kWh", counter({h: v * 1.01 for h, v in cut(r, EM, END).items()}), 1) for r, n in em.items()]
gasrows = counter(truth["gas"])
k = len(gasrows) // 2
off = gasrows[k][1]
gasrows = [(t, s if i < k else s - off, x) for i, (t, s, x) in enumerate(gasrows)]  # meter swap
rest = [
    ("sensor.gas_meter", "m³", gasrows, 1),
    ("sensor.water_main_total", "L", [(t, s * 5000, x * 5000) for t, s, x in counter(truth["gas"])], 1),
    ("sensor.sigen_inverter_pv1_accumulated_energy", "kWh", counter(cut("solar", SIG, END)), 1),
    ("sensor.fridge_energy", "Wh", counter(truth["gas"], 0, 1000), 1),
]


def grid_new(i, e):
    return {"type": "grid", "stat_energy_from": i, "stat_energy_to": e, "stat_cost": None, "stat_compensation": None}


prefs = {
    "energy_sources": [
        grid_new(P + names["import"], P + names["export"]),
        {"type": "solar", "stat_energy_from": P + names["solar"]},
        {"type": "battery", "stat_energy_from": P + names["discharge"], "stat_energy_to": P + names["charge"]},
        {"type": "gas", "stat_energy_from": "sensor.gas_meter", "stat_cost": None},
    ],
    "device_consumption": [{"stat_consumption": "sensor.fridge_energy"}],
}
prefs_old = {
    "energy_sources": [
        {
            "type": "grid",
            "flow_from": [{"stat_energy_from": "sensor.power_meter_consumption", "stat_cost": None}],
            "flow_to": [{"stat_energy_to": "sensor.power_meter_exported", "stat_compensation": None}],
        },
        {"type": "solar", "stat_energy_from": "sensor.inverter_total_yield"},
    ],
    "device_consumption": [],
}


def registry(ser):
    def f(s):
        return (
            "huawei_solar"
            if "inverter_total_y" in s or "daily_yield" in s or "power_meter" in s
            else "sigen" if "sigen" in s else "energy_manager" if ".em_" in s else "mqtt"
        )

    e = [{"entity_id": s[0], "platform": f(s[0])} for s in ser]
    return {
        "data": {
            "entities": [x for x in e if x["platform"] != "huawei_solar"],
            "deleted_entities": [x for x in e if x["platform"] == "huawei_solar"],
        }
    }


def make_tar(path, db, prefs, reg, key=None, exclude=False):
    files = {
        "data/.storage/energy": json.dumps({"data": prefs}).encode(),
        "data/.storage/core.entity_registry": json.dumps(reg).encode(),
        "data/.storage/core.config": json.dumps({"data": {"time_zone": "Australia/Sydney"}}).encode(),
        "data/secrets.yaml": b"x: y",
        "data/../../evil": b"no",
    }
    if not exclude:
        files["data/home-assistant_v2.db"] = db.read_bytes()

    def fill(t):
        for n, b in files.items():
            i = tarfile.TarInfo(n)
            i.size = len(b)
            t.addfile(i, io.BytesIO(b))

    meta = json.dumps(
        {"slug": "x", "protected": bool(key), "homeassistant": {"version": "2026.12.0", "exclude_database": exclude}}
    ).encode()
    if key:
        import securetar

        with securetar.SecureTarArchive(path, "w", password=key) as ar:
            i = tarfile.TarInfo("./backup.json")
            i.size = len(meta)
            ar.tar.addfile(i, io.BytesIO(meta))
            with ar.create_tar("./homeassistant.tar.gz") as t:
                fill(t)
    else:
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as t:
            fill(t)
        with tarfile.open(path, "w") as o:
            for n, b in (("./backup.json", meta), ("./homeassistant.tar.gz", buf.getvalue())):
                i = tarfile.TarInfo(n)
                i.size = len(b)
                o.addfile(i, io.BytesIO(b))
