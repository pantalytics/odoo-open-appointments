# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import ValidationError

from ..tools import to_utc


class AppointmentSlot(models.Model):
    """Opening hours of one day of the week, or one fixed time."""

    _name = "pan.appointment.slot"
    _description = "Appointment Opening Hours"
    _order = "type_id, slot_type, weekday, start_hour, start_datetime, id"

    type_id = fields.Many2one(
        "pan.appointment.type", required=True, index=True, ondelete="cascade"
    )
    category = fields.Selection(related="type_id.category")
    based_on = fields.Selection(related="type_id.based_on")
    slot_type = fields.Selection(
        [("recurring", "Every Week"), ("unique", "Once")],
        default="recurring",
        required=True,
    )
    weekday = fields.Selection(
        [
            ("1", "Monday"),
            ("2", "Tuesday"),
            ("3", "Wednesday"),
            ("4", "Thursday"),
            ("5", "Friday"),
            ("6", "Saturday"),
            ("7", "Sunday"),
        ],
        "Day",
        default="1",
    )
    start_hour = fields.Float("From", default=9.0)
    end_hour = fields.Float("To", default=17.0)
    start_datetime = fields.Datetime("Start")
    end_datetime = fields.Datetime("End")
    allday = fields.Boolean("All Day")
    # Archived ones as well: without anybody it would read as for everybody
    user_ids = fields.Many2many(
        "res.users", string="Only With", context={"active_test": False}
    )
    resource_ids = fields.Many2many(
        "pan.appointment.resource", string="Only For", context={"active_test": False}
    )

    def write(self, vals):
        result = super().write(vals)
        # Odoo looks before the change only: not into the hours of somebody else's type
        self.check_access("write")
        return result

    @api.constrains(
        "slot_type", "weekday", "start_hour", "end_hour", "start_datetime",
        "end_datetime",
    )  # fmt: skip
    def _check_times(self):
        for slot in self:
            if slot.slot_type == "unique":
                if not slot.start_datetime or not slot.end_datetime:
                    raise ValidationError(self.env._("Fill in the start and the end."))
                if slot.start_datetime > slot.end_datetime or (
                    slot.start_datetime == slot.end_datetime and not slot.allday
                ):
                    raise ValidationError(self.env._("It ends before it starts."))
            elif not slot.weekday:
                raise ValidationError(self.env._("Choose a day."))
            elif not 0 <= slot.start_hour < slot.end_hour <= 24:
                raise ValidationError(
                    self.env._(
                        "Opening hours are between 0:00 and 24:00 and end later than they start."
                    )
                )

    @api.onchange("start_datetime")
    def _onchange_start_datetime(self):
        if self.start_datetime and (
            not self.end_datetime or self.end_datetime <= self.start_datetime
        ):
            self.end_datetime = fields.Datetime.add(
                self.start_datetime, hours=self.type_id.duration or 1
            )

    def _get_moment(self):
        """Start and stop of a fixed time. A whole day is one on the clock of the type."""
        self.ensure_one()
        if not self.allday:
            return self.start_datetime, self.end_datetime
        midnight = {"hour": 0, "minute": 0, "second": 0, "microsecond": 0}
        tz = self.type_id.tz
        first = self.start_datetime.replace(**midnight)
        last = fields.Datetime.add(self.end_datetime.replace(**midnight), days=1)
        return to_utc(first, tz), to_utc(last, tz)
