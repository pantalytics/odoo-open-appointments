# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.addons.pan_appointments.models.booking import RAW
from odoo.tools.misc import clean_context

# With one of these it is an appointment, and not a wish or something that is off
MADE = ("booked", "attended")


class AppointmentBooking(models.Model):
    """One opportunity for each booking, once it is booked."""

    _inherit = "pan.appointment.booking"

    opportunity_id = fields.Many2one(
        "crm.lead",
        "Opportunity",
        index="btree_not_null",
        ondelete="set null",
        copy=False,
        readonly=True,
        groups="sales_team.group_sale_salesman",
    )
    # Stays when somebody deletes the opportunity: no second one then
    had_opportunity = fields.Boolean(
        copy=False, readonly=True, groups="base.group_system"
    )

    @api.model_create_multi
    def create(self, vals_list):
        bookings = super().create(vals_list)
        if not self._is_importing():
            for booking in bookings._as_app():
                if booking._make_opportunity():
                    booking._log_on_subjects()
        return bookings

    def _tell_change(self, before):
        if before["state"] not in MADE:
            self._as_app()._make_opportunity()
        super()._tell_change(before)

    def _make_opportunity(self):
        """Whether one was made."""
        self.ensure_one()
        if (
            self.state not in MADE
            or not self.type_id.create_opportunity
            or self.had_opportunity
            # It is about an opportunity already, or an applicant: that is no customer
            or any(self[name] for name in self._get_subjects())
        ):
            return False
        Lead = self.env["crm.lead"].with_company(self.company_id)
        # What somebody sent as a default is not for here, and the salesperson hears of the booking already
        context = {
            **clean_context(Lead.env.context),
            "mail_auto_subscribe_no_notify": True,
            "mail_create_nosubscribe": True,
        }
        lead = Lead.with_context(context).create(self._get_opportunity_values())
        self.with_context(pan_raw=RAW).write(
            {"opportunity_id": lead.id, "had_opportunity": True}
        )
        if self.event_id:
            event = self._get_event_model(self.user_id).browse(self.event_id.id)
            event.opportunity_id = lead.id
        return True

    def _get_opportunity_values(self):
        company = self.company_id
        salesperson = self._of_company(self.user_id) or self._of_company(
            self.type_id.user_id
        )
        lang = salesperson.lang or company.partner_id.lang or "en_US"
        values = {
            "type": "opportunity",
            "name": self.with_context(lang=lang).display_name,
            "company_id": company.id,
            "user_id": salesperson.id,
            "description": self._get_opportunity_notes(lang),
        }
        if not salesperson:
            values["team_id"] = False
        if team := self._of_company(self.type_id.team_id):
            values["team_id"] = team.id
        if partner := self._of_company(self.partner_id):
            values["partner_id"] = partner.id
        else:
            # The contact went to another company since
            values |= {
                "contact_name": self.contact_name,
                "email_from": self.email,
                "phone": self.phone,
            }
        return values

    def _of_company(self, record):
        """Only what the opportunity may have: a booking never fails because of it."""
        record = record.filtered("active")
        if record._name == "res.users":
            record = record.filtered(lambda u: not u.share)
        return record.filtered_domain(record._check_company_domain(self.company_id))

    def _get_opportunity_notes(self, lang):
        """The answers, and what the customer typed that is not on the contact. The contact itself is not changed."""
        booking = self.with_context(lang=lang)
        partner = booking.partner_id
        typed = [
            (self._get_label(booking, name), booking[name])
            for name, known in (
                ("contact_name", partner.name),
                ("email", partner.email),
                ("phone", partner.phone),
            )
            if booking[name] and booking[name] != known
        ]
        answers = [
            (question.name, ", ".join(a.value for a in inputs if a.value))
            for question, inputs in booking.answer_ids.grouped("question_id").items()
        ]
        if not typed and not answers:
            return False
        return self.env["ir.qweb"]._render(
            "pan_appointments_crm.opportunity_notes",
            {"lines": typed + answers},
            lang=lang,
            minimal_qcontext=True,
        )

    def _get_label(self, booking, name):
        return booking._fields[name]._description_string(booking.env)

    # The salesperson a customer knows

    def _book_online(self, kind, start, who, places, values):
        """Nothing of it is on the pages: which times are free does not change by it."""
        partner = self.env["res.partner"].browse(values.get("partner_id"))
        invite = self.env["pan.appointment.invite"].browse(values.get("invite_id"))
        people = kind._get_salespeople(partner, invite)
        kind = kind.with_context(pan_salespeople=people.ids)
        return super()._book_online(kind, start, who, places, values)

    def _complete(self):
        if not self.user_id:
            people = self.type_id._get_salespeople(self.partner_id, self.invite_id)
            self = self.with_context(pan_salespeople=people.ids)
        return super()._complete()
