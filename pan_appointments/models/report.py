# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models
from odoo.tools import SQL, drop_view_if_exists


class AppointmentReport(models.Model):
    """One row for each booking, with what can be counted."""

    _name = "pan.appointment.report"
    _description = "Appointments Analysis"
    _auto = False
    _order = "start desc, id desc"
    _rec_name = "booking_id"

    booking_id = fields.Many2one(
        "pan.appointment.booking", "Appointment", readonly=True
    )
    type_id = fields.Many2one("pan.appointment.type", "Type", readonly=True)
    company_id = fields.Many2one("res.company", readonly=True)
    user_id = fields.Many2one("res.users", "With", readonly=True)
    partner_id = fields.Many2one("res.partner", "Customer", readonly=True)
    # The table of the lines, so that a booking of two tables counts once in the total
    resource_ids = fields.Many2many(
        "pan.appointment.resource",
        relation="pan_appointment_booking_line",
        column1="booking_id",
        column2="resource_id",
        string="Resources",
        readonly=True,
    )
    state = fields.Selection(
        selection=lambda self: (
            self.env["pan.appointment.booking"]
            ._fields["state"]
            ._description_selection(self.env)
        ),
        string="Status",
        readonly=True,
    )
    start = fields.Datetime("Date", readonly=True)
    weekday = fields.Selection(
        selection=lambda self: (
            self.env["pan.appointment.slot"]
            ._fields["weekday"]
            ._description_selection(self.env)
        ),
        string="Day",
        readonly=True,
        help="On the clock of the type.",
    )
    count = fields.Integer("Appointments", readonly=True)
    hours = fields.Float(readonly=True, help="Without what is cancelled.")
    places = fields.Integer("People", readonly=True, help="Without what is cancelled.")
    no_show = fields.Integer("No Shows", readonly=True)
    cancelled = fields.Integer(readonly=True)
    days_ahead = fields.Float(
        "Booked Days Ahead", aggregator="avg", readonly=True, digits=(16, 1)
    )

    def init(self):
        drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(
            SQL(
                "CREATE VIEW %s AS (%s)", SQL.identifier(self._table), self._get_query()
            )
        )

    def _get_query(self):
        return SQL(
            """
            SELECT b.id, b.id AS booking_id, b.type_id, b.company_id, b.user_id,
                   b.partner_id, b.state, b.start,
                   EXTRACT(ISODOW FROM b.start AT TIME ZONE 'UTC' AT TIME ZONE t.tz)::int::varchar
                       AS weekday,
                   1 AS count,
                   CASE WHEN b.state = 'cancelled' THEN 0
                        ELSE EXTRACT(EPOCH FROM b.stop - b.start) / 3600 END AS hours,
                   CASE WHEN b.state = 'cancelled' THEN 0 ELSE b.places END AS places,
                   CASE WHEN b.state = 'no_show' THEN 1 ELSE 0 END AS no_show,
                   CASE WHEN b.state = 'cancelled' THEN 1 ELSE 0 END AS cancelled,
                   -- Nothing for what was put in afterwards, or came from another system
                   CASE WHEN b.create_date <= b.start
                        THEN EXTRACT(EPOCH FROM b.start - b.create_date) / 86400 END AS days_ahead
              FROM pan_appointment_booking b
              JOIN pan_appointment_type t ON t.id = b.type_id
            """
        )

    def action_open_booking(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": "pan.appointment.booking",
            "res_id": self.booking_id.id,
            "view_mode": "form",
            "views": [(False, "form")],
        }
