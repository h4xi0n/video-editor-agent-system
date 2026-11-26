"""Command line interfaces for VEAS and VEAS-Lite."""

from veas.cli.lite import cli as lite_cli
from veas.cli.main import cli as main_cli

__all__ = ["main_cli", "lite_cli"]
