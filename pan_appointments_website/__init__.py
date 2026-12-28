# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from . import controllers
from . import models


def uninstall_hook(env):
    """Every website has a copy of the menu item, of which only the first has an xml id."""
    env["website.menu"].search([("url", "=", "/appointments")]).unlink()
