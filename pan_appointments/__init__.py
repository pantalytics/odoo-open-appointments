# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from . import models
from . import controllers
from . import wizard


def uninstall_hook(env):
    """The bookings go before what they point to. The meetings stay in the calendar."""
    env.cr.execute("DELETE FROM pan_appointment_booking")
    env.invalidate_all()
