# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Saved user settings for the desktop app."""

from PyQt6.QtCore import QSettings

ORGANIZATION = "caplinthane"
APPLICATION = "pdf-to-kindle"


def load_settings():
    """Return the user settings store for the desktop app."""
    return QSettings(ORGANIZATION, APPLICATION)
