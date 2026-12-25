# Copyright (C) 2026 Roving Ronin
# SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
"""Reading history from backups and databases. Nothing here writes to a source."""

from __future__ import annotations

import errno
import json
import re
import shutil
import sqlite3
import tarfile
import tempfile
from bisect import bisect_right
from collections.abc import Callable, Iterable
from itertools import pairwise
from datetime import datetime, tzinfo
from pathlib import Path, PurePosixPath
from zoneinfo import ZoneInfo

from .meterdata import is_meter_data, load_meter_data
from .model import ENERGY, HOUR, VOLUME, KeyNeeded, Options, Series, Source, SourceError

DB_NAME = "home-assistant_v2.db"

DAILY = re.compile(r"hourly|daily|weekly|monthly|quarterly|yearly|today|_(minutes|hour|day|week|month|quarter|year)(_|$)")


# --- Opening sources -------------------------------------------------------

def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


WANTED_STORAGE = {"energy", "core.entity_registry", "core.config"}


def wanted_member(name: str) -> str | None:
    """Return the flat file name for a backup member we need, else None."""
    parts = [p for p in PurePosixPath(name).parts if p not in (".", "/")]
    if parts and parts[0] == "data":
        parts = parts[1:]
    if len(parts) == 1 and parts[0] in (DB_NAME, DB_NAME + "-wal"):
        return parts[0]
    if len(parts) == 2 and parts[0] == ".storage" and parts[1] in WANTED_STORAGE:
        return parts[1]
    return None


def copy_members(tar: tarfile.TarFile, dest: Path) -> None:
    # Works in stream mode, and never uses names from the archive as paths.
    for member in tar:
        target = wanted_member(member.name) if member.isfile() else None
        if target and (src := tar.extractfile(member)):
            with open(dest / target, "wb") as out:
                shutil.copyfileobj(src, out, 1024 * 1024)


def open_backup(src: Source, path: Path, dest: Path, key: str | None) -> None:
    try:
        outer = tarfile.open(path, "r:*")
    except tarfile.TarError as err:
        raise SourceError(f"Not a readable backup file ({err})") from err
    with outer:
        members = {str(PurePosixPath(m.name)): m for m in outer if m.isfile()}
        meta = {}
        for name in ("backup.json", "snapshot.json"):
            if name in members:
                meta = json.loads(outer.extractfile(members[name]).read())
        ha = meta.get("homeassistant")
        if isinstance(ha, dict):
            src.version = ha.get("version")
            if ha.get("exclude_database"):
                raise SourceError("This backup was made without the database, so it has "
                                  "no energy history. Use a backup that includes history.")
        elif isinstance(ha, str):
            src.version = ha
        inner = next((n for n in ("homeassistant.tar.gz", "homeassistant.tar")
                      if n in members), None)
        if inner is None:
            if DB_NAME in members or f"data/{DB_NAME}" in members:
                for member in members.values():
                    if target := wanted_member(member.name):
                        with open(dest / target, "wb") as out:
                            shutil.copyfileobj(outer.extractfile(member), out)
                return
            raise SourceError("No Home Assistant data in this file. It may be an "
                              "add-on or partial backup.")
        fileobj = outer.extractfile(members[inner])
        gz = inner.endswith(".gz")
        if meta.get("protected"):
            from securetar import SecureTarFile  # comes with Home Assistant

            if not key:
                raise KeyNeeded("This backup is encrypted. Enter its encryption key.")
            try:
                with SecureTarFile(gzip=gz, password=key, fileobj=fileobj) as tar:
                    copy_members(tar, dest)
            except Exception as err:  # securetar raises several types by version
                if isinstance(err, OSError) and err.errno == errno.ENOSPC:
                    raise
                raise KeyNeeded("That key didn't open the backup. Check it and try again.") from err
        else:
            try:
                with tarfile.open(fileobj=fileobj, mode="r|gz" if gz else "r|") as tar:
                    copy_members(tar, dest)
            except (tarfile.TarError, EOFError, OSError) as err:
                if isinstance(err, OSError) and err.errno == errno.ENOSPC:
                    raise
                raise SourceError(f"The backup looks damaged ({err})") from err


def connect(db: Path, dest: Path) -> sqlite3.Connection:
    wal = db.with_name(db.name + "-wal")
    if db.parent != dest and wal.exists() and wal.stat().st_size:
        # Recent rows live in the -wal file. Reading it needs a scratch copy.
        shutil.copyfile(db, dest / DB_NAME)
        shutil.copyfile(wal, dest / (DB_NAME + "-wal"))
        db = dest / DB_NAME
        wal = dest / (DB_NAME + "-wal")
    if wal.exists() and wal.stat().st_size:
        con = sqlite3.connect(db)  # our own scratch copy
        con.execute("PRAGMA query_only=1")
        return con
    return sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro&immutable=1", uri=True)


def read_storage(src: Source, folder: Path) -> None:
    if data := load_json(folder / "energy"):
        src.energy = data.get("data") or None
    if data := load_json(folder / "core.config"):
        src.tz = (data.get("data") or {}).get("time_zone")
    if data := load_json(folder / "core.entity_registry"):
        reg = data.get("data") or {}
        for key in ("deleted_entities", "entities"):  # live entries win
            for ent in reg.get(key) or []:
                if ent.get("entity_id"):
                    src.registry[ent["entity_id"]] = ent.get("platform")



# --- Reading statistics ----------------------------------------------------

def classify_unit(sid: str, unit: str | None) -> str | None:
    if unit in ENERGY:
        return "energy"
    if unit in VOLUME:
        return "volume"
    if re.search(r"(_cost|_compensation)(_\d+)?$", sid):
        return "cost"
    if unit and (re.fullmatch(r"[A-Z]{3}", unit) or unit in "$€£¥"):
        return "cost"
    return None


def read_database(src: Source, con: sqlite3.Connection, options: Options) -> None:
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not {"statistics", "statistics_meta"} <= tables:
        raise SourceError("This database has no long-term statistics tables. They were "
                          "added in Home Assistant 2021.8.")
    if "schema_changes" in tables:
        row = con.execute("SELECT schema_version FROM schema_changes "
                          "ORDER BY change_id DESC LIMIT 1").fetchone()
        src.schema = row[0] if row else None
    cols = {r[1] for r in con.execute("PRAGMA table_info(statistics)")}
    text_ts = "CAST(strftime('%s', start) AS INTEGER)"
    if "start_ts" in cols:
        ts = f"COALESCE(start_ts, {text_ts})" if "start" in cols else "start_ts"
    else:
        ts = text_ts

    meta = con.execute("SELECT id, statistic_id, unit_of_measurement, has_sum "
                       "FROM statistics_meta ORDER BY statistic_id").fetchall()
    add_statistics(src, meta, lambda mid: con.execute(
        f"SELECT {ts} AS t, state, sum FROM statistics "  # noqa: S608 ts is one of the fixed strings above
        "WHERE metadata_id=? AND sum IS NOT NULL ORDER BY t", (mid,)), options)


def add_statistics(
    src: Source, meta: Iterable, rows: Callable[[int], Iterable], options: Options
) -> None:
    """Add every running total worth looking at.

    meta: (id, statistic_id, unit, has_sum); rows(id): (start time in seconds, state, sum), oldest first.
    """
    try:
        tz = ZoneInfo(src.tz) if src.tz else None
    except (KeyError, ValueError, OSError):  # a zone this system doesn't have
        tz = None
    for mid, sid, unit, has_sum in meta:
        if not sid or not has_sum:
            src.ignored["not a running total"] += 1
            continue
        kind = classify_unit(sid, unit)
        if kind is None:
            src.ignored[f"unit {unit or 'none'}"] += 1
            continue
        s = Series(src.label, sid, unit or "", kind, daily=bool(DAILY.search(sid.lower())), live=src.live)
        measure(s, rows(mid), ENERGY.get(unit) or VOLUME.get(unit) or 1.0, options, tz)
        if not s.hours:
            src.no_rows += 1
            continue
        # "sensor.x" is in the registry; "integration:x" was added by that integration
        s.platform = sid.split(":", 1)[0] if ":" in sid else src.registry.get(sid)
        src.series.append(s)


def after_reset(rows: list, i: int, prev_state: float | None, prev_sum: float, factor: float,
                daily: bool, tz: tzinfo | None = None) -> tuple[float | None, bool]:
    """When the running total fell, what was really used that hour, if something started again from zero.

    Returns (use, or None when it only went backwards; whether it was Home Assistant's running total that restarted).
    """
    t, state, total = rows[i]
    fell = prev_sum - total
    midnight = daily and tz and datetime.fromtimestamp(int(t), tz).hour in (0, 23)
    # A sensor that restarts every day but doesn't say so: Home Assistant subtracted the day from the running total
    # At midnight it can already have counted some of the new day by the end of the hour, such as a battery charging
    if state is not None and prev_state is not None and 0 <= state <= (0.9 if midnight else 0.1) * prev_state \
            and abs((prev_state - state) - fell) <= 0.05 * prev_state:
        if midnight:
            return state, False
        # Unless the reading comes straight back: a glitch, and adding it again cancels it out
        later = [state, *(r[1] for r in rows[i + 1:i + 4] if r[1] is not None)]
        comes_back = any(b - a >= 0.8 * prev_state for a, b in pairwise(later))
        return (None if comes_back else state), False
    # Home Assistant found no recent statistics to carry on from (it was off for longer than it keeps them): the
    # running total began again at 0, whatever the sensor said
    if prev_sum * factor > 1 and abs(total) <= 0.02 * prev_sum:
        # A lifetime counter kept counting meanwhile, and its own reading says how much
        if not daily and state is not None and prev_state is not None and state >= prev_state:
            return state - prev_state, True
        return max(total, 0.0), True
    return None, False


def measure(s: Series, rows, factor: float, options: Options, tz: tzinfo | None = None) -> None:
    """Turn running totals into hourly use, and note anything odd."""
    prev_t = prev_state = None
    changed = back = None  # when the total last changed; the first row after the last long gap
    prev_sum = 0.0  # as Home Assistant does, the first row counts from zero
    rows = [r for r in rows if r[0] is not None]
    for i, (t, state, total) in enumerate(rows):
        t = int(t) // HOUR
        if t == prev_t:
            s.duplicates += 1
            continue
        delta = (total - prev_sum) * factor
        if delta < -1e-6 and s.kind != "cost":
            used, restarted = after_reset(rows, i, prev_state, prev_sum, factor, s.daily, tz)
            if used is not None:
                delta = used * factor
            if restarted:
                s.restarts.append((t, prev_sum * factor))
        elif delta < 0 and prev_t is not None and t - prev_t > options.gap_hours and prev_sum > 1 \
                and abs(total) <= 0.02 * prev_sum:
            # Money can go down, but not to nothing over an outage: its running total started again too
            delta = total * factor
            s.restarts.append((t, prev_sum * factor))
        if prev_t is not None and t - prev_t > 1:
            missing = t - prev_t - 1
            if missing >= options.gap_hours:
                s.gaps.append((prev_t, t, delta))
                back = t
            else:
                s.short_gaps += 1
        if delta < -1e-6 and s.kind != "cost":
            s.backwards.append((t, delta))
        if state is not None and prev_state is not None and state < 0.9 * prev_state \
                and not s.daily and s.kind != "cost":
            s.resets.append((t, prev_state * factor, state * factor))
        since = t - (changed if changed is not None else prev_t if prev_t is not None else t)
        glitch = s.kind == "energy" and delta > options.max_kwh + options.max_kwh_catch_up * since
        if glitch:
            s.spikes.append((t, delta))
        else:
            s.hours.append(t)
            s.use.append(delta)
            if prev_t is not None and t - prev_t > 1:
                s.after_gaps.append((prev_t, t))
        if abs(delta) > 1e-6:
            # Frozen: rows kept coming with the same total. A gap is listed as a gap.
            still = changed if back is None or changed is None else max(changed, back)
            if still is not None and t - still >= options.stuck_hours and s.kind != "cost" and not glitch:
                s.stuck.append((still, t, delta))
            changed = t
        prev_t, prev_sum = t, total
        if state is not None:
            prev_state = state
    if changed is not None and prev_t - changed >= options.stuck_hours:
        cut_tail(s, changed, prev_t)


def cut_tail(s: Series, changed: int, last: int) -> None:
    """Leave out what was recorded after the last change.

    A helper keeps its last total for as long as Home Assistant runs, long after the device it counted is gone. Those
    hours would say nothing was used, over another instance that did record them.
    """
    s.ended = last
    keep = bisect_right(s.hours, changed)
    del s.hours[keep:], s.use[keep:]
    s.gaps = [g for g in s.gaps if g[1] <= changed]
    s.after_gaps = [g for g in s.after_gaps if g[1] <= changed]
    s.restarts = [r for r in s.restarts if r[0] <= changed]
    s.resets = [r for r in s.resets if r[0] <= changed]



def load(path: Path, label: str, file: str, options: Options, key: str | None = None) -> Source:
    """Read a backup, a database, a config folder or electricity meter data, without changing it."""
    src = Source(label, file)
    if not path.exists():
        raise SourceError("File not found")
    if path.is_file() and is_meter_data(path):
        load_meter_data(src, path, options)
        return src
    if path.is_file():
        with open(path, "rb") as file:
            if file.read(40).removeprefix(b"\xef\xbb\xbf").upper().startswith(b"DATE,GENERATED,EXPORTED"):
                raise SourceError("This is PVOutput's export of daily totals. They can't be placed in hours. The PVOutput Uploader "
                                  "integration brings PVOutput's history into Home Assistant hour by hour, and it's read from there.")
    with tempfile.TemporaryDirectory(prefix="ha_energy_") as tmp:
        dest = Path(tmp)
        if path.is_dir():
            db, storage = path / DB_NAME, path / ".storage"
        elif tarfile.is_tarfile(path):
            try:
                open_backup(src, path, dest, key)
            except (tarfile.TarError, EOFError, ValueError) as err:
                raise SourceError(f"The backup looks damaged or incomplete ({err})") from err
            db, storage = dest / DB_NAME, dest
        else:
            db, storage = path, path.parent / ".storage"
        if not db.exists():
            raise SourceError(f"There is no {DB_NAME} inside. It may have been left out, or this "
                              "system may use MariaDB or PostgreSQL, which isn't "
                              "supported yet.")
        read_storage(src, storage)
        con = None
        try:
            con = connect(db, dest)
            read_database(src, con, options)
        except sqlite3.DatabaseError as err:
            raise SourceError(f"The database can't be read ({err}). It may be damaged or "
                              "copied while Home Assistant was running.") from err
        finally:
            if con:
                con.close()  # Windows can't delete the scratch copy while open
    return src
