"""Smoke tests for the package skeleton."""

from importlib.metadata import version

import gpdk


def test_version_matches_distribution():
    """The package exposes the installed distribution version."""
    assert isinstance(gpdk.__version__, str)
    assert gpdk.__version__ == version("gpdk")


def test_paths_point_inside_the_package():
    """PATH.module points at the installed gpdk package directory."""
    assert gpdk.PATH.module.name == "gpdk"
    assert gpdk.PATH.repo == gpdk.PATH.module.parent
