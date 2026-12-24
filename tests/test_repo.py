"""The repo's own files agree with each other."""

import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).parent.parent
COMPONENT = ROOT / "custom_components" / "utility_history_assistant"


def test_issue_validator_lists_every_form_heading():
    """A heading missing from the validator's TEMPLATES gets good issues closed."""
    text = (ROOT / ".github/workflows/issue_validator.yaml").read_text(encoding="utf-8")
    copies = re.findall(r"const TEMPLATES = (\{.*\});", text)
    assert len(copies) == 3
    assert len(set(copies)) == 1
    for template in json.loads(copies[0]).values():
        form = yaml.safe_load((ROOT / ".github/ISSUE_TEMPLATE" / template["file"]).read_text(encoding="utf-8"))
        labels = [f["attributes"]["label"] for f in form["body"] if f["type"] not in ("markdown", "checkboxes")]
        assert template["headings"] == labels
        assert set(template["distinctive"]) <= set(labels)


def test_every_source_file_states_the_licence():
    for path in COMPONENT.rglob("*.py"):
        head = path.read_text(encoding="utf-8")[:200]
        assert "SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial" in head, path


def test_nothing_left_from_the_repo_this_was_copied_from():
    files = {*ROOT.glob(".github/**/*.y*ml"), *COMPONENT.rglob("*.py")}
    for path in files - {COMPONENT / "engine" / "matching.py"}:  # names it on purpose
        assert not re.search(r"utility[-_ ]bill", path.read_text(encoding="utf-8"), re.I), path
