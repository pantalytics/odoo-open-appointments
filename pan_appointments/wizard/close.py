# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo import fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain

from ..models.booking import OPEN
from ..tools import day_start, to_local


class AppointmentClose(models.TransientModel):
    """Rooms or tables that cannot be booked for a while."""

    _name = "pan.appointment.close"
    _description = "Close Resources"

    resource_ids = fields.Many2many(
        "pan.appointment.resource",
        required=True,
        default=lambda self: (
            self.env.context.get("active_ids")
            if self.env.context.get("active_model") == "pan.appointment.resource"
            else False
        ),
    )
    start = fields.Datetime(
        "From", required=True, default=lambda self: self._get_day()[0]
    )
    stop = fields.Datetime(
        "Until", required=True, default=lambda self: self._get_day()[1]
    )
    reason = fields.Char()

    def _get_day(self):
        """Today, all of it: who closes for a week chooses days, not hours."""
        tz = self.env.user.tz or "UTC"
        first = day_start(to_local(fields.Datetime.now(), tz).date(), tz)
        return first, first + timedelta(hours=23, minutes=59)

    def action_apply(self):
        if self.start >= self.stop:
            raise UserError(self.env._("It ends before it starts."))
        self.resource_ids.check_access("write")
        self.env["resource.calendar.leaves"].sudo().create(
            [
                {
                    "name": self.reason or self.env._("Closed"),
                    "resource_id": resource.resource_id.id,
                    "calendar_id": resource.resource_calendar_id.id,
                    "company_id": resource.company_id.id,
                    "date_from": self.start,
                    "date_to": self.stop,
                }
                for resource in self.resource_ids
            ]
        )
        Booking = self.env["pan.appointment.booking"]
        booked = Booking.search(
            Booking._get_holding_domain(OPEN)
            & Domain("line_ids.resource_id", "in", self.resource_ids.ids)
            & Domain("start", "<", self.stop)
            & Domain("stop", ">", self.start)
        )
        if not booked:
            return {"type": "ir.actions.act_window_close"}
        # Closing cancels nothing by itself: show who has to be called
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "pan_appointments.booking_action"
        )
        action.update(
            name=self.env._("Booked While Closed"),
            domain=[("id", "in", booked.ids)],
            view_mode="list,form",
            views=[(False, "list"), (False, "form")],
            context={},
        )
        return action
