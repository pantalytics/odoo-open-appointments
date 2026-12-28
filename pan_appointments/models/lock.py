# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class AppointmentLock(models.Model):
    """One row for everybody and everything that can be booked, to book them one at a time."""

    _name = "pan.appointment.lock"
    _description = "Appointment Lock"
    _log_access = False
    _rec_name = "key"

    key = fields.Char(required=True)
    count = fields.Integer()

    _key_unique = models.Constraint("UNIQUE(key)", "This is locked already.")

    def _take(self, keys):
        """Nobody else books ``keys`` until this transaction ends.

        The row is written, not only locked: a transaction that waited here has read the database before the other
        one booked, and writing a row that changed since makes PostgreSQL refuse and Odoo start it again from the
        beginning. In one order for everybody, so that two never wait for each other.
        """
        for key in sorted(set(keys)):
            self.env.cr.execute(
                """INSERT INTO pan_appointment_lock (key, count) VALUES (%s, 1)
                   ON CONFLICT (key) DO UPDATE SET count = pan_appointment_lock.count + 1""",
                [key],
            )
