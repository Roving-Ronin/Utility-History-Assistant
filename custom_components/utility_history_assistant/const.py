# Copyright (C) 2026 Roving Ronin
# SPDX-License-Identifier: AGPL-3.0-only OR LicenseRef-Commercial
"""Constants for Utility History Assistant."""

DOMAIN = "utility_history_assistant"
NAME = "Utility History"
PANEL_URL = "utility-history"
STATIC_URL = f"/{DOMAIN}_static"

#: The most a single upload may be. Backups with add-ons can be several GB.
MAX_UPLOAD = 20 * 1024**3
