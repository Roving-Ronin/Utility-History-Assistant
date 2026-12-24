# Copyright (C) 2026 Roving Ronin
# SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
"""The website says the same as the integration does."""

import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from custom_components.utility_history_assistant.engine import matching
from custom_components.utility_history_assistant.engine.model import Series, Source

ROOT = Path(__file__).parent.parent
spec = importlib.util.spec_from_file_location("build_site", ROOT / "scripts" / "build_site.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)

RUN = """
import { readFileSync } from "node:fs";
const { match, asJson } = await import(process.argv[1]);
const { data, cases, files } = JSON.parse(readFileSync(0, "utf8"));
console.log(JSON.stringify({
  roles: cases.map(([name, platform, kind]) => { const r = match(data, name, platform, kind); return [r.role, r.sure]; }),
  files: files.map(asJson),
}));
"""
MORE = ["house_solar_energy", "grid_import_energy", "gas_meter", "garden_water_total", "powerwall_charged", "fridge_energy",
        "total_yield", "phase_a_import_energy", "Kitchen_Energy", "sigen_plant_total_imported_energy_2", "hot_water_energy"]


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_the_browser_finds_the_same_meters():
    names = [*MORE, "pvoutput_uploader:1234_v1"]
    for known in matching.KNOWN:
        for name in known.get("sensors", {}):
            names += [name.replace("n_", "3_"), f"my_device_{name}"]
    platforms = [None, "mqtt", "utility_meter", *(p for k in matching.KNOWN for p in k["platforms"])]
    cases = [(f"sensor.{n}" if ":" not in n else n, p, kind) for n in names for p in platforms for kind in ("energy", "volume")]
    series = [Series(source="x", sid=n, unit="kWh" if kind == "energy" else "L", kind=kind, platform=p) for n, p, kind in cases]
    matching.assign_roles(Source(label="made up", file="x.db", series=series))
    files = sorted(matching.KNOWN_FOLDER.glob("*.json"))
    files = [f for f in files if f.name != "index.json"]
    stdin = json.dumps({"data": builder.site_data(), "cases": cases, "files": [json.loads(f.read_text(encoding="utf-8")) for f in files]})
    done = subprocess.run([shutil.which("node"), "--input-type=module", "-e", RUN, (ROOT / "site" / "match.js").as_uri()],  # noqa: S603
                          input=stdin, capture_output=True, text=True, check=True, timeout=60)
    got = json.loads(done.stdout)
    wrong = [(c, r, [s.role, s.confidence]) for c, r, s in zip(cases, got["roles"], series, strict=True) if r != [s.role, s.confidence]]
    assert not wrong, wrong[:5]
    assert got["files"] == [f.read_text(encoding="utf-8") for f in files]
