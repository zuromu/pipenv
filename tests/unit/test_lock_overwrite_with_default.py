"""Unit tests for category pins surviving the default-category overwrite."""

from __future__ import annotations

from pipenv.routines.lock import overwrite_with_default


def test_disjoint_markers_keep_category_pin():
    default = {"six": {"version": "==1.17.0", "markers": "sys_platform == 'darwin'"}}
    dev = {"six": {"version": "==1.16.0", "markers": "sys_platform == 'win32'"}}

    result = overwrite_with_default(default, dev)

    assert result["six"] == {"version": "==1.16.0", "markers": "sys_platform == 'win32'"}


def test_overlapping_markers_prefer_default_pin():
    default = {"six": {"version": "==1.17.0", "markers": "sys_platform == 'darwin'"}}
    dev = {"six": {"version": "==1.16.0", "markers": "python_version >= '3.10'"}}

    result = overwrite_with_default(default, dev)

    assert result["six"] == default["six"]


def test_unmarked_entries_still_prefer_default_pin():
    default = {"six": {"version": "==1.17.0"}}
    dev = {"six": {"version": "==1.16.0"}}

    result = overwrite_with_default(default, dev)

    assert result["six"] == {"version": "==1.17.0"}


def test_packages_only_in_one_category_are_untouched():
    default = {"six": {"version": "==1.17.0"}}
    dev = {"requests": {"version": "==2.32.0", "markers": "sys_platform == 'win32'"}}

    result = overwrite_with_default(default, dev)

    assert result == {
        "requests": {"version": "==2.32.0", "markers": "sys_platform == 'win32'"},
    }
