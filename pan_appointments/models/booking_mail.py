# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64

from odoo import models


class AppointmentBooking(models.Model):
    """Who is told what. The customer and the guests by mail, colleagues the way they chose in their preferences."""

    _inherit = "pan.appointment.booking"

    def _tell(self, news):
        """``news``: request, booked, moved or cancelled."""
        for booking in self.sudo():
            booking._mail_customer(news)
            booking._notify_colleagues(news)

    def _get_template(self, news):
        self.ensure_one()
        own = {
            "booked": self.type_id.booked_template_id,
            "cancelled": self.type_id.cancelled_template_id,
        }.get(news)
        return own or self.env.ref(
            f"pan_appointments.mail_{news}", raise_if_not_found=False
        )

    def _mail_customer(self, news):
        """One mail each, so that nobody reads the address of another and only the customer gets the link."""
        self.ensure_one()
        template = self._get_template(news)
        if not template:
            return
        mails = self.env["mail.mail"].sudo()
        ics = False
        if news in ("booked", "moved") and self.state == "booked" and self.event_id:
            ics = self.event_id.sudo()._get_ics_file().get(self.event_id.id)
        for partner in self.partner_id | self.guest_ids:
            if not partner.email:
                continue
            values = {
                "recipient_ids": [(6, 0, partner.ids)],
                "email_to": False,
                "email_cc": False,
                # Not the visitor who booked, whom Odoo calls Public user
                "author_id": self.company_id.partner_id.id,
            }
            if ics:
                values["attachments"] = [
                    ("appointment.ics", base64.b64encode(ics)),
                ]
            is_guest = partner != self.partner_id
            mail_id = template.with_context(
                pan_guest=is_guest, lang=self._get_lang()
            ).send_mail(
                self.id,
                email_values=values,
                email_layout_xmlid="mail.mail_notification_light",
            )
            mails |= mails.browse(mail_id)
        mails.send_after_commit()

    def _get_colleagues(self):
        """The person, or who is responsible when there is none, and who follows the type."""
        self.ensure_one()
        people = self.user_id or self.type_id.user_id
        followers = self.type_id.message_partner_ids.filtered(
            lambda p: any(not u.share for u in p.user_ids)
        )
        colleagues = people.filtered("active").partner_id | followers
        if not self.env.context.get("pan_online"):
            colleagues -= self.env.user.partner_id
        return colleagues - self.partner_id

    def _tell_other_person(self, before, told):
        """Who it was with, and who it is with now. ``told``: they get the news of the move already."""
        self.ensure_one()
        booking = self.sudo()
        me = self.env.user.partner_id
        booking._notify(before.partner_id - me, "other")
        if not told and self.state in ("request", "booked"):
            booking._notify(self.user_id.partner_id - me, self.state)

    def _notify_colleagues(self, news):
        self._notify(self._get_colleagues(), news)

    def _notify(self, colleagues, news):
        self.ensure_one()
        for colleague in colleagues:
            user = colleague.user_ids.filtered(lambda u: not u.share)[:1]
            lang = colleague.lang or self.env.lang or "en_US"
            booking = self.with_context(lang=lang)
            _ = booking.env._
            title = {
                "request": _("To confirm: %s", booking.display_name),
                "booked": _("New appointment: %s", booking.display_name),
                "moved": _("Moved: %s", booking.display_name),
                "cancelled": _("Cancelled: %s", booking.display_name),
                "other": _("With somebody else: %s", booking.display_name),
            }[news]
            tz = user.tz or self.type_id.tz
            body = self.env["ir.qweb"]._render(
                "pan_appointments.colleague_message",
                {
                    "booking": booking,
                    "when": booking._format_when(tz, lang),
                    "tz": tz,
                },
                lang=lang,
                minimal_qcontext=True,
            )
            booking.message_notify(
                partner_ids=colleague.ids,
                subject=title,
                body=body,
                email_layout_xmlid="mail.mail_notification_light",
                email_from=self._get_sender(),
                author_id=self.partner_id.id
                if self.env.context.get("pan_online")
                else self.env.user.partner_id.id,
            )

    def _get_sender(self):
        """The company, as what a customer types is never the sender of a mail."""
        self.ensure_one()
        return self.company_id.email_formatted or self.env.user.email_formatted
