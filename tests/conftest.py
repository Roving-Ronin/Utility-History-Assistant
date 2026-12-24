"""Fixtures for Utility History Assistant tests."""

import pytest


@pytest.fixture
def integration(recorder_mock, enable_custom_integrations):
    """A real recorder (set up before Home Assistant, as it must be), and custom_components/ allowed to load."""
    yield
