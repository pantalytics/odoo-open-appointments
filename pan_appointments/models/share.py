# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models
from odoo.exceptions import AccessError


class AppointmentInvite(models.Model):
    """A link that was sent about something: an opportunity, an applicant. What is booked with it belongs to that."""

    _inherit = "pan.appointment.invite"

    def _get_subjects(self):
        """The fields with what a link can be about. The booking and the meeting have a field of the same name."""
        return []

    @api.model_create_multi
    def create(self, vals_list):
        invites = super().create(vals_list)
        # Not only what was sent: a default in the context does the same
        invites._check_subjects(self._get_subjects())
        return invites

    def write(self, vals):
        result = super().write(vals)
        self._check_subjects([name for name in self._get_subjects() if name in vals])
        return result

    def _check_subjects(self, names):
        """What is booked is told there as superuser: only for what who makes the link can see."""
        if self.env.su:
            return
        for name in names:
            if records := self.sudo()[name]:
                records.sudo(False).check_access("read")


class AppointmentBooking(models.Model):
    """What a booking is about follows from its link."""

    _inherit = "pan.appointment.booking"

    def _get_subjects(self):
        return self.env["pan.appointment.invite"]._get_subjects()

    @api.model_create_multi
    def create(self, vals_list):
        if names := self._get_subjects():
            self._check_no_subject(
                [name for vals in vals_list for name in vals if vals[name]]
            )
            if self.env.su:
                vals_list = [self._with_subjects(names, vals) for vals in vals_list]
        bookings = super().create(vals_list)
        if names and not self._is_importing():
            for booking in bookings._as_app():
                booking._log_on_subjects()
        return bookings

    def write(self, vals):
        self._check_no_subject(vals)
        return super().write(vals)

    def _check_no_subject(self, names):
        if not self.env.su and set(names) & set(self._get_subjects()):
            raise AccessError(
                self.env._("What an appointment is about comes from its link.")
            )

    def _with_subjects(self, names, vals):
        """Of the link, and for Migrate of the meeting that was there."""
        if self._is_importing():
            source = self.env["calendar.event"].browse(vals.get("event_id"))
        else:
            source = self.env["pan.appointment.invite"].browse(vals.get("invite_id"))
        return {**{name: source[name].id for name in names if source[name]}, **vals}

    def _without_inner_defaults(self):
        self = super()._without_inner_defaults()
        if self.env.su:
            return self
        inner = {f"default_{name}" for name in self._get_subjects()}
        return self.with_context(
            {k: v for k, v in self.env.context.items() if k not in inner}
        )

    def _get_event_values(self):
        about = {name: self[name].id for name in self._get_subjects() if self[name]}
        return {**super()._get_event_values(), **about}

    def _get_event_model(self, person):
        nothing = {f"default_{name}": False for name in self._get_subjects()}
        return (
            super()
            ._get_event_model(person)
            .with_context(default_res_model_id=False, **nothing)
        )

    # What happens is told there

    def _tell_change(self, before):
        super()._tell_change(before)
        self._as_app()._log_on_subjects(before)

    def _log_on_subjects(self, before=None):
        """A note on what the booking is about. ``before``: the snapshot, or nothing when it is new."""
        self.ensure_one()
        news = self._get_news(before)
        for name in self._get_subjects() if news else []:
            if record := self[name]:
                self._log_on(record, news)

    def _get_news(self, before):
        """``state`` when that changed, else what did."""
        if not before or before["state"] != self.state:
            return "state"
        if before["moment"] != (self.start, self.stop):
            return "moved"
        if before["person"] != self.user_id:
            return "person"
        key = self._get_customer_key(self.partner_id, self.email)
        return "customer" if before["customer"] != key else None

    def _log_on(self, record, news):
        """In the language and on the clock of who the record is of."""
        user = record.user_id
        lang = user.lang or self.company_id.partner_id.lang or "en_US"
        booking = self.with_context(lang=lang)
        _ = booking.env._
        titles = {
            "moved": _("Moved"),
            "person": _("With somebody else"),
            "customer": _("Another customer"),
        }
        states = dict(booking._fields["state"]._description_selection(booking.env))
        tz = user.tz or self.type_id.tz
        body = self.env["ir.qweb"]._render(
            "pan_appointments.subject_message",
            {
                "booking": booking,
                "title": titles.get(news) or states[self.state],
                "when": booking._format_when(tz, lang),
                "tz": tz,
            },
            lang=lang,
            minimal_qcontext=True,
        )
        online = self.env.context.get("pan_online")
        author = self.partner_id if online else self.env.user.partner_id
        record.sudo()._message_log(body=body, author_id=author.id)
