# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
from datetime import timedelta

from odoo import api, fields, models
from odoo.tools import email_normalize

from ..tools import make_ics


class AppointmentBooking(models.Model):
    """Who is told what. The customer and the guests by mail, colleagues the way they chose in their preferences."""

    _inherit = "pan.appointment.booking"

    def _tell(self, news, but=None):
        """``news``: request, booked, moved or cancelled. ``but``: who hears something else."""
        for booking in self.sudo():
            but = but or booking.partner_id.browse()
            partners = booking.partner_id | booking.guest_ids
            booking._mail_customers(news, partners - but)
            booking._notify(booking._get_colleagues() - but, news)

    def _get_template(self, news):
        self.ensure_one()
        own = {
            "booked": self.type_id.booked_template_id,
            "cancelled": self.type_id.cancelled_template_id,
        }.get(news)
        if own and own.sudo().model == self._name:
            return own
        return self.env.ref(f"pan_appointments.mail_{news}", raise_if_not_found=False)

    def _mail_customers(self, news, partners, with_link=True):
        """One mail each, so that nobody reads the address of another and only the customer gets the link."""
        self.ensure_one()
        template = self._get_template(news)
        if not template:
            return
        mails = self.env["mail.mail"].sudo()
        for partner in partners:
            email = partner.email
            if partner == self.partner_id:
                email = self.email or email
            if not email:
                continue
            # Mostly the address of the contact, or another one that was given for this appointment
            known = email_normalize(email) == partner.email_normalized
            values = {
                "recipient_ids": [(6, 0, partner.ids if known else [])],
                "email_to": False if known else email,
                "email_cc": False,
                # Not the visitor who booked, whom Odoo calls Public user
                "author_id": self.company_id.partner_id.id,
            }
            is_guest = not with_link or partner != self.partner_id
            cancelled = news in ("cancelled", "request")
            ics = self._has_ics(news) and self._get_ics(is_guest, cancelled)
            if ics:
                values["attachments"] = [
                    ("appointment.ics", base64.b64encode(ics)),
                ]
            mail_id = template.with_context(
                pan_guest=is_guest, lang=self._get_lang()
            ).send_mail(
                self.id,
                email_values=values,
                email_layout_xmlid="mail.mail_notification_light",
            )
            mails |= mails.browse(mail_id)
        mails.send_after_commit()

    def _has_ics(self, news):
        if news in ("cancelled", "request"):
            # It is in their calendar, and has to go from there
            return self.env.context.get("pan_was_booked")
        return news in ("booked", "moved") and self.state == "booked"

    def _get_ics(self, is_guest=False, cancelled=False):
        """The appointment for the customer's own calendar: a move changes what is there, a cancellation removes it.

        Not Odoo's file of the meeting, that has the addresses of everybody in it.
        """
        self.ensure_one()
        _ = self.with_context(lang=self._get_lang()).env._
        kind = self.type_id
        video = self.event_id.videocall_location
        lines = [
            kind.name,
            self.user_id and _("With %s", self.user_id.name),
            video,
            not is_guest and _("Move or cancel: %s", self.url),
        ]
        return make_ics(
            uid=f"pan-appointment-{self.id}-{int(self.create_date.timestamp())}",
            sequence=max(
                0, int((fields.Datetime.now() - self.create_date).total_seconds())
            ),
            start=self.start,
            stop=self.stop,
            summary=f"{kind.name}, {self.company_id.name}",
            location=kind._get_location() or video,
            description="\n".join(line for line in lines if line),
            cancelled=cancelled,
        )

    # Reminders

    @api.model
    def _remind_customers(self):
        """What came due since the last time. Called by Odoo's job for reminders."""
        now = fields.Datetime.now()
        since = self.env.context.get("lastcall") or now - timedelta(weeks=1)
        alarms = self.env["calendar.alarm"].search(
            [("alarm_type", "!=", "notification")]
        )
        if not alarms:
            return
        ahead = timedelta(minutes=max(alarms.mapped("duration_minutes")) + 1)
        coming = self.search(
            [("state", "=", "booked"), ("start", ">", now), ("start", "<", now + ahead)]
        )
        for booking in coming:
            for alarm in booking.type_id.reminder_ids & alarms:
                due = booking.start - timedelta(minutes=alarm.duration_minutes)
                # Who booked after that moment knows
                if max(since, booking.create_date) <= due < now:
                    booking._remind(alarm)

    def _remind(self, alarm):
        self.ensure_one()
        if alarm.alarm_type == "email":
            self._mail_customers("reminder", self.partner_id | self.guest_ids)
        elif alarm.alarm_type == "sms" and self.phone:
            # Only with Odoo's module for text messages
            _ = self.with_context(lang=self._get_lang()).env._
            self._message_sms(
                body=_(
                    "Reminder: %(what)s, %(when)s.",
                    what=self.type_id.name,
                    when=self.when,
                ),
                sms_numbers=[self.phone],
            )

    def _schedule_reminders(self):
        """Wake Odoo's job for reminders at the right moments."""
        now = fields.Datetime.now()
        moments = {
            booking.start - timedelta(minutes=alarm.duration_minutes)
            for booking in self
            for alarm in booking.type_id.reminder_ids
            if alarm.alarm_type != "notification"
        }
        if moments := sorted(m for m in moments if m > now):
            cron = self.env.ref("calendar.ir_cron_scheduler_alarm").sudo()
            cron._trigger(at=moments)

    def _is_seen_by(self, user):
        """Following a type takes no more than reading it, the message shows the customer."""
        booking = self.with_user(user).with_context(
            allowed_company_ids=user.company_ids.ids
        )
        return not user.share and booking.has_access("read")

    def _get_colleagues(self):
        """The person, or who is responsible when there is none, and who follows the type."""
        self.ensure_one()
        people = self.user_id or self.type_id.user_id
        followers = self.type_id.message_partner_ids.filtered(
            lambda p: any(self._is_seen_by(u) for u in p.user_ids)
        )
        colleagues = people.filtered("active").partner_id | followers
        if not self.env.context.get("pan_online"):
            colleagues -= self.env.user.partner_id
        return colleagues - self.partner_id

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
        """The company, as what a customer types is never the sender of a mail. Else the colleague it is with."""
        self.ensure_one()
        booking = self.sudo()
        senders = (booking.company_id, booking.user_id, booking.type_id.user_id)
        for sender in (*senders, self.env.user):
            if sender.email:
                return sender.email_formatted
        return False
