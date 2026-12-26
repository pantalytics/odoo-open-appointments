# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import secrets
from datetime import timedelta

from odoo import api, fields, models
from odoo.addons.base.models.res_partner import _tz_get
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import format_datetime, format_time

from ..tools import to_local

HOLDING = ("request", "booked", "attended", "no_show")
OPEN = ("request", "booked")
# In the context of the writes of the booking itself. An object, so that nobody can send it over RPC.
RAW = object()


class AppointmentBooking(models.Model):
    """One customer at one time, with a person or with resources."""

    _name = "pan.appointment.booking"
    _description = "Appointment"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "start desc, id desc"
    _rec_names_search = ["contact_name", "email", "phone"]

    type_id = fields.Many2one(
        "pan.appointment.type", "Type", required=True, index=True, ondelete="restrict"
    )
    company_id = fields.Many2one(
        "res.company", compute="_compute_company_id", store=True, index=True
    )
    based_on = fields.Selection(related="type_id.based_on")
    state = fields.Selection(
        [
            ("request", "To Confirm"),
            ("booked", "Booked"),
            ("attended", "Attended"),
            ("no_show", "No Show"),
            ("cancelled", "Cancelled"),
        ],
        "Status",
        default="booked",
        required=True,
        index=True,
        tracking=True,
        copy=False,
        group_expand=True,
    )
    start = fields.Datetime(required=True, index=True, tracking=True)
    stop = fields.Datetime(
        "End",
        required=True,
        index=True,
        compute="_compute_stop",
        store=True,
        readonly=False,
        precompute=True,
    )
    duration = fields.Float(compute="_compute_duration")
    user_id = fields.Many2one(
        "res.users",
        "With",
        index=True,
        tracking=True,
        ondelete="restrict",
        domain="[('share', '=', False)]",
    )
    line_ids = fields.One2many(
        "pan.appointment.booking.line", "booking_id", "Places", copy=False
    )
    resource_ids = fields.Many2many(
        "pan.appointment.resource",
        string="Resources",
        compute="_compute_resource_ids",
        inverse="_inverse_resource_ids",
        search="_search_resource_ids",
    )
    places = fields.Integer("People", default=1, required=True, tracking=True)

    partner_id = fields.Many2one(
        "res.partner", "Customer", required=True, index=True, tracking=True
    )
    contact_name = fields.Char(
        "Name", compute="_compute_contact", store=True, readonly=False, precompute=True
    )
    email = fields.Char(
        compute="_compute_contact", store=True, readonly=False, precompute=True
    )
    phone = fields.Char(
        compute="_compute_contact", store=True, readonly=False, precompute=True
    )
    guest_ids = fields.Many2many(
        "res.partner", "pan_appointment_booking_guest_rel", string="Guests"
    )
    answer_ids = fields.One2many(
        "pan.appointment.answer.input", "booking_id", "Answers", copy=False
    )
    note = fields.Text("Internal Note")
    cancel_reason = fields.Text("Reason", copy=False)
    tz = fields.Selection(
        _tz_get,
        "Time Zone",
        compute="_compute_contact",
        store=True,
        readonly=False,
        precompute=True,
    )
    lang = fields.Char(
        compute="_compute_contact", store=True, readonly=False, precompute=True
    )
    when = fields.Char(compute="_compute_when", compute_sudo=True)

    invite_id = fields.Many2one(
        "pan.appointment.invite", "Link", index=True, ondelete="set null", copy=False
    )
    event_id = fields.Many2one(
        "calendar.event", "Meeting", index=True, ondelete="set null", copy=False
    )
    token = fields.Char(copy=False, readonly=True, groups="pan_appointments.group_user")
    url = fields.Char(
        "Link for the Customer",
        compute="_compute_url",
        compute_sudo=True,
        groups="pan_appointments.group_user",
    )
    move_count = fields.Integer("Moved by the Customer", copy=False, readonly=True)
    key = fields.Char(copy=False, readonly=True, groups="base.group_system")
    is_busy = fields.Boolean(compute="_compute_is_busy")
    can_handle = fields.Boolean(compute="_compute_can_handle")

    _token_unique = models.Constraint("UNIQUE(token)", "This token is in use.")
    _key_unique = models.Constraint("UNIQUE(key)", "This was booked already.")
    _event_unique = models.Constraint(
        "UNIQUE(event_id)", "This meeting belongs to another appointment."
    )
    _places_positive = models.Constraint(
        "CHECK(places > 0)", "An appointment is for 1 person or more."
    )
    _ends_later = models.Constraint(
        "CHECK(stop > start)", "The appointment ends before it starts."
    )

    # Fields

    @api.depends(
        "type_id.company_id", "line_ids.resource_id.company_id", "user_id.company_id"
    )
    def _compute_company_id(self):
        for booking in self:
            booking.company_id = (
                booking.type_id.company_id
                or booking.line_ids.resource_id.company_id[:1]
                or booking.user_id.company_id
                or self.env.company
            )

    @api.depends("start", "type_id")
    def _compute_stop(self):
        for booking in self:
            # On the form the one before the change; a record in the database is moved in write()
            origin = booking._origin if booking.id != booking._origin.id else None
            length = timedelta(hours=booking.type_id.duration or 1)
            if (
                origin
                and origin.start
                and origin.stop
                and origin.type_id == booking.type_id
            ):
                length = origin.stop - origin.start
            booking.stop = booking.start and booking.start + length

    @api.depends("start", "stop")
    def _compute_duration(self):
        for booking in self:
            length = (
                booking.stop - booking.start
                if booking.start and booking.stop
                else timedelta()
            )
            booking.duration = length.total_seconds() / 3600

    @api.depends("line_ids.resource_id")
    def _compute_resource_ids(self):
        for booking in self:
            booking.resource_ids = booking.line_ids.resource_id

    def _inverse_resource_ids(self):
        for booking in self:
            booking._set_lines(booking.resource_ids)

    def _search_resource_ids(self, operator, value):
        return [("line_ids.resource_id", operator, value)]

    @api.depends("partner_id", "type_id")
    def _compute_contact(self):
        for booking in self:
            partner = booking.partner_id
            booking.tz = booking.tz or partner.tz or booking.type_id.tz
            if booking._origin and booking._origin.partner_id == partner:
                booking.contact_name = booking.contact_name
                booking.email = booking.email
                booking.phone = booking.phone
                booking.lang = booking.lang
                continue
            booking.contact_name = partner.name
            booking.email = partner.email
            booking.phone = partner.phone
            booking.lang = partner.lang

    @api.depends("start", "stop", "tz", "lang")
    def _compute_when(self):
        """The moment as the customer reads it: their language, their clock."""
        for booking in self:
            booking.when = (
                booking._format_when(booking.tz, booking._get_lang())
                if booking.start and booking.stop
                else False
            )

    @api.depends("token")
    def _compute_url(self):
        for booking in self:
            booking.url = (
                f"{booking.get_base_url()}/appointments/booking/{booking.token}"
                if booking.token
                else False
            )

    @api.depends("type_id", "contact_name", "partner_id")
    def _compute_display_name(self):
        for booking in self:
            name = booking.contact_name or booking.partner_id.name
            booking.display_name = ": ".join(filter(None, [booking.type_id.name, name]))

    @api.depends("start", "stop", "user_id")
    def _compute_is_busy(self):
        """Something else in the calendar of the person: told to who plans, not refused."""
        for booking in self:
            person = booking.user_id
            if not (person and booking.start and booking.stop and booking.type_id):
                booking.is_busy = False
                continue
            agenda = booking.type_id._get_people_agenda(
                person, booking.start, booking.stop, booking._origin
            )
            booking.is_busy = bool(agenda[person.id][0]) and any(
                start < booking.stop and stop > booking.start
                for start, stop in agenda[person.id][0]
            )

    @api.depends_context("uid")
    def _compute_can_handle(self):
        everything = self.env.user.has_group("pan_appointments.group_user")
        for booking in self:
            responsible = booking.user_id or booking.sudo().type_id.user_id
            booking.can_handle = everything or responsible == self.env.user

    def _get_lang(self):
        self.ensure_one()
        known = {code for code, _name in self.env["res.lang"].get_installed()}
        for lang in (
            self.lang,
            self.partner_id.lang,
            self.company_id.partner_id.lang,
            self.env.lang,
        ):
            if lang in known:
                return lang
        return "en_US"

    def _format_when(self, tz, lang):
        self.ensure_one()
        env = self.env(context={**self.env.context, "lang": lang})
        day = format_datetime(env, self.start, tz=tz, dt_format="EEEE d MMMM y")
        first = format_time(env, self.start, tz=tz, time_format="short")
        last = format_time(env, self.stop, tz=tz, time_format="short")
        if to_local(self.start, tz).date() != to_local(self.stop, tz).date():
            last = format_datetime(env, self.stop, tz=tz, dt_format="EEEE d MMMM") + (
                f" {last}"
            )
        if self.type_id.hide_duration:
            return f"{day}, {first}"
        return f"{day}, {first} - {last}"

    # Making and changing

    @api.model_create_multi
    def create(self, vals_list):
        importing = self._is_importing()
        self._check_event(vals_list)
        vals_list = [
            {
                **vals,
                # A link that customers have already keeps working
                "token": importing and vals.get("token") or secrets.token_urlsafe(24),
            }
            for vals in vals_list
        ]
        bookings = super(
            AppointmentBooking,
            self.with_context(
                mail_create_nosubscribe=True, mail_auto_subscribe_no_notify=True
            ),
        ).create(vals_list)
        if importing:
            bookings.filtered(lambda b: b.state == "booked")._schedule_reminders()
            return bookings.with_env(self.env)
        for booking in bookings:
            booking.with_context(pan_raw=RAW)._complete()
            booking._check_free()
            booking._sync_event()
            booking._schedule_reminders()
            if booking.state in OPEN and booking.stop > fields.Datetime.now():
                booking._tell("request" if booking.state == "request" else "booked")
        return bookings.with_env(self.env)

    def _check_event(self, vals_list):
        """The meeting is written as superuser: nobody points a booking to a meeting that is not theirs."""
        if not self.env.su and any(vals.get("event_id") for vals in vals_list):
            raise AccessError(self.env._("The appointment makes its own meeting."))

    def write(self, vals):
        self._check_event([vals])
        if {"token", "key", "type_id"} & vals.keys() and not self.env.su:
            if "type_id" not in vals or any(
                b.type_id.id != vals["type_id"] for b in self
            ):
                raise UserError(self.env._("Make a new appointment for another type."))
        # Who gets it is told by us, with the time and the customer
        self = self.with_context(mail_auto_subscribe_no_notify=True)
        if self._is_importing() or self.env.context.get("pan_raw") is RAW:
            return super().write(vals)
        if "start" in vals and not vals.get("stop"):
            start = fields.Datetime.to_datetime(vals["start"])
            if not start:
                raise UserError(self.env._("An appointment needs a start."))
            for booking in self:
                stop = start + (booking.stop - booking.start)
                booking.write({**vals, "stop": stop})
            return True
        if vals.get("partner_id"):
            partner = self.env["res.partner"].browse(vals["partner_id"])
            if any(b.partner_id != partner for b in self):
                vals = {
                    "contact_name": partner.name,
                    "email": partner.email,
                    "phone": partner.phone,
                    "lang": partner.lang,
                    **vals,
                }
        before = {
            b: (b.start, b.stop, b.state, b.user_id, b.sudo()._get_event_partners())
            for b in self
        }
        result = super().write(vals)
        if not {
            "start", "stop", "state", "user_id", "line_ids", "resource_ids",
            "places", "partner_id", "guest_ids", "contact_name",
        } & vals.keys():  # fmt: skip
            return result
        for booking in self:
            start, stop, state, person, partners = before[booking]
            if "places" in vals and booking.line_ids and "resource_ids" not in vals:
                booking._set_lines(booking.line_ids.resource_id)
            if booking.state in HOLDING:
                booking._check_free()
            booking._sync_event(partners)
            booking._schedule_reminders()
            booking._tell_change(
                (start, stop) != (booking.start, booking.stop), state, person
            )
        return result

    def _tell_change(self, moved, state, person):
        """One mail for one change: what is over, and coming or not coming, is no news for the customer."""
        self.ensure_one()
        if self.stop <= fields.Datetime.now():
            return
        if person != self.user_id and state in OPEN:
            self._tell_other_person(person, moved)
        if self.state == "cancelled" != state:
            self.with_context(pan_was_booked=state == "booked")._tell("cancelled")
        elif self.state == "booked" and state in ("request", "cancelled"):
            self._tell("booked")
        elif self.state == "request" and state != "request" and not moved:
            self._tell("request")
        elif moved and self.state in OPEN:
            self._tell("moved")

    @api.ondelete(at_uninstall=False)
    def _unlink_except_coming(self):
        """The mail about it would be deleted along with it, before it is sent."""
        now = fields.Datetime.now()
        if any(b.state in OPEN and b.stop > now for b in self):
            raise UserError(
                self.env._(
                    "Cancel the appointment first, so that the customer is told."
                )
            )

    def unlink(self):
        """The meeting goes with it."""
        events = self.sudo().event_id.with_context(pan_from_booking=True)
        result = super().unlink()
        events.exists().unlink()
        return result

    def _is_importing(self):
        """Migrate fills bookings that are over or known to everybody: nothing is checked, made or sent."""
        return self.env.su and self.env.context.get("pan_appointment_import")

    # Buttons

    def _check_handle(self):
        """Who has the appointment may answer for it, next to who runs them all."""
        self.check_access("read")
        if not all(self.mapped("can_handle")):
            raise AccessError(self.env._("This appointment is not yours."))
        return self.sudo()

    def action_confirm(self):
        self._check_handle().filtered(lambda b: b.state != "booked").write(
            {"state": "booked"}
        )

    def action_attended(self):
        self._check_started()
        self._check_handle().write({"state": "attended"})

    def action_no_show(self):
        self._check_started()
        self._check_handle().write({"state": "no_show"})

    def _check_started(self):
        if any(b.start > fields.Datetime.now() for b in self):
            raise UserError(self.env._("This appointment has not started yet."))
        if any(b.state == "cancelled" for b in self):
            raise UserError(self.env._("This appointment is cancelled."))

    def action_cancel(self):
        """Asks for a reason first, which the customer reads."""
        self._check_handle()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Cancel Appointment"),
            "res_model": "pan.appointment.cancel",
            "view_mode": "form",
            "target": "new",
            "context": {"default_booking_ids": self.ids},
        }

    def action_open_event(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": "calendar.event",
            "res_id": self.event_id.id,
            "view_mode": "form",
        }

    def _cancel(self, reason=False):
        self.filtered(lambda b: b.state in OPEN).write(
            {"state": "cancelled", "cancel_reason": reason}
        )

    @api.constrains("answer_ids")
    def _check_answers(self):
        for answer in self.answer_ids:
            choice = answer.value_answer_id
            if choice and choice.question_id != answer.question_id:
                raise ValidationError(
                    self.env._("This choice belongs to another question.")
                )


class AppointmentBookingLine(models.Model):
    """The part of a resource one booking takes."""

    _name = "pan.appointment.booking.line"
    _description = "Appointment Resource Use"
    _order = "booking_id, id"
    _rec_name = "resource_id"

    booking_id = fields.Many2one(
        "pan.appointment.booking", required=True, index=True, ondelete="cascade"
    )
    resource_id = fields.Many2one(
        "pan.appointment.resource", required=True, index=True, ondelete="restrict"
    )
    capacity_reserved = fields.Integer("People")
    capacity_used = fields.Integer(
        "Places Taken", help="All of them when the resource is not shared."
    )
    type_id = fields.Many2one(related="booking_id.type_id", store=True, index=True)
    start = fields.Datetime(related="booking_id.start", store=True)
    stop = fields.Datetime(related="booking_id.stop", store=True)
    state = fields.Selection(related="booking_id.state", store=True)

    _booking_resource_unique = models.Constraint(
        "UNIQUE(booking_id, resource_id)", "This resource is in the booking already."
    )
