"""Explicit, reversible per-user Windows sign-in startup for Elleson Host.

This uses the normal HKCU Run entry. It is deliberately not a Windows service,
watchdog, or stealth mechanism: the signed-in user retains the tray Exit action,
can disable startup, and can uninstall the app.
"""
from __future__ import annotations

import os
import ntpath
import sys

RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
VALUE_NAME = 'Elleson Remote'


def startup_command(exe_path: str | None = None) -> str:
    """Command for the installed one-file host, not a Python development launcher."""
    if exe_path is None:
        if not getattr(sys, 'frozen', False):
            raise RuntimeError('Start with Windows is available for the installed host EXE.')
        exe_path = sys.executable
    if not exe_path or '"' in exe_path:
        raise ValueError('Invalid installed host executable path.')
    full_path = ntpath.normpath(exe_path) if ntpath.isabs(exe_path) else os.path.abspath(exe_path)
    return '"' + full_path + '"'


def is_enabled(exe_path: str | None = None, registry=None) -> bool:
    """True only when this EXE is the target of our HKCU Run entry."""
    if registry is None:
        if sys.platform != 'win32':
            return False
        import winreg as registry
    try:
        expected = startup_command(exe_path)
        with registry.OpenKey(registry.HKEY_CURRENT_USER, RUN_KEY) as key:
            actual, _ = registry.QueryValueEx(key, VALUE_NAME)
        return isinstance(actual, str) and actual.casefold() == expected.casefold()
    except (OSError, ValueError, RuntimeError):
        return False


def set_enabled(enabled: bool, exe_path: str | None = None, registry=None) -> None:
    """User-initiated toggle. Never hides the agent or prevents the user exiting it."""
    if registry is None:
        if sys.platform != 'win32':
            raise RuntimeError('Windows startup settings are only available on Windows.')
        import winreg as registry
    # Confirm this is the installed EXE before writing an autostart entry.
    if enabled:
        command = startup_command(exe_path)
        with registry.CreateKey(registry.HKEY_CURRENT_USER, RUN_KEY) as key:
            registry.SetValueEx(key, VALUE_NAME, 0, registry.REG_SZ, command)
    else:
        try:
            with registry.OpenKey(registry.HKEY_CURRENT_USER, RUN_KEY, 0, registry.KEY_SET_VALUE) as key:
                registry.DeleteValue(key, VALUE_NAME)
        except FileNotFoundError:
            pass
