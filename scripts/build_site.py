#!/usr/bin/env python3
# Copyright (C) 2026 Roving Ronin
# SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
"""Build the website (GitHub Pages): site/, with what's known about each integration as data.json.

    python scripts/check_integrations.py --status status.json   # optional: how each compares with its latest source
    python scripts/build_site.py --out _site --status status.json
    python -m http.server -d _site
"""

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "utility_history_assistant"
#: How to add an integration, for Claude: the website offers it to copy
SKILL = ROOT / ".claude" / "skills" / "add-integration" / "SKILL.md"
sys.path.insert(0, str(COMPONENT))

from engine import matching  # noqa: E402  (needs the path above)
from engine.model import MAIN_ROLES, ROLE_NAMES  # noqa: E402


def site_data(status: dict | None = None) -> dict:
    """Everything the pages show, and the patterns match.js needs."""
    return {
        "integrations": matching.KNOWN,
        "meters": {**{role: ROLE_NAMES[role] for role in MAIN_ROLES}, "house": "House consumption"},
        "generic": matching.GENERIC,
        "part": matching.PART.pattern,
        "skip": sorted(matching.NOT_METERS),
        "derived": sorted(matching.DERIVED),
        "status": status,
    }


def main() -> None:
    """Write the site to a folder."""
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--status", type=Path)
    args = parser.parse_args()
    status = json.loads(args.status.read_text(encoding="utf-8")) if args.status else None
    shutil.copytree(ROOT / "site", args.out, dirs_exist_ok=True)
    shutil.copy(COMPONENT / "brand" / "icon.png", args.out)
    shutil.copy(SKILL, args.out / "add-integration.md")
    (args.out / "data.json").write_text(json.dumps(site_data(status), ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
