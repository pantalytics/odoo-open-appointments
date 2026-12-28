# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import secrets
from zlib import crc32

from odoo import fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import email_normalize

from .booking import OPEN, RAW


class AppointmentBooking(models.Model):
    """What follows from a change: the check, the meeting, the reminders and the news."""

    _inherit = "pan.appointment.booking"

    def _check_event(self, vals_list):
        """The meeting is written as superuser: nobody points a booking to a meeting that is not theirs."""
        if not self.env.su and any(vals.get("event_id") for vals in vals_list):
            raise AccessError(self.env._("The appointment makes its own meeting."))

    def _without_inner_defaults(self):
        """The same by way of a default, which anybody can send in the context."""
        if self.env.su:
            return self
        inner = {f"default_{f}" for f in ("event_id", "key", "token", "move_count")}
        return self.with_context(
            {k: v for k, v in self.env.context.items() if k not in inner}
        )

    def _with_customer(self, vals_list):
        """Who has no contact yet: the name is typed, and we find or make it. That takes no right to change contacts."""
        self.browse().check_access("create")
        chosen = self.default_get(["partner_id"]).get("partner_id")
        Type = self.env["pan.appointment.type"]
        out = []
        for vals in vals_list:
            known = vals.get("partner_id") or "partner_id" not in vals and chosen
            if not known and (vals.get("contact_name") or "").strip():
                kind = Type.browse(vals.get("type_id"))
                vals = {**vals, "partner_id": self._find_customer(kind, vals).id}
            out.append(vals)
        return out

    def _find_customer(self, kind, values):
        """The contact with this address, or a new one. What is known of somebody is not changed."""
        email = email_normalize(values.get("email") or "")
        # Of the type only: which company it becomes without one depends on who is free
        companies = kind.sudo().company_id.parent_ids
        Partner = self.env["res.partner"]
        domain = [
            ("email_normalized", "=", email),
            ("company_id", "in", [False, *companies.ids]),
        ]
        found = email and Partner.search(domain, limit=1, order="id")
        if email and not found:
            # Two bookings of somebody new at the same moment: the second starts again and finds the contact. A number
            # and not the address, that would stay behind
            number = crc32(email.encode()) % 1000
            self.env["pan.appointment.lock"].sudo()._take([f"customer-{number}"])
        return found or Partner.sudo().create(
            {
                "name": values.get("contact_name") or email.split("@")[0],
                "email": email or values.get("email"),
                "phone": values.get("phone"),
                "lang": self.env.lang,
                "tz": values.get("tz"),
            }
        ).sudo(self.env.su)

    def _get_snapshot(self):
        self.ensure_one()
        return {
            "moment": (self.start, self.stop),
            "state": self.state,
            "holds": self._holds_time(),
            "person": self.user_id,
            "customer": self._get_customer_key(self.partner_id, self.email),
            "guests": self.guest_ids,
            "partners": self.sudo()._get_booking_partners(),
            "takes": self._get_takes(),
        }

    def _get_booking_partners(self):
        """Everybody who is in the meeting because of the booking, or was in one from Enterprise."""
        return self.user_id.partner_id | self.partner_id | self.guest_ids

    def _get_customer_key(self, partner, email):
        """Two contacts with one address are the same customer, one contact with a new address is not told yet."""
        return email_normalize(email or partner.email or "") or f"partner-{partner.id}"

    def _get_takes(self):
        """Everything it takes from somebody else: when this stays the same, nothing has to be free."""
        lines = self.sudo().line_ids
        return (
            self.start,
            self.stop,
            self.user_id,
            self.places,
            {(line.resource_id.id, line.capacity_used) for line in lines},
        )

    def _is_coming(self):
        return self.state in OPEN and self.stop > fields.Datetime.now()

    def _check_chosen(self, before=None):
        """Who is chosen is copied, mailed and written as superuser: only who they can see, and of this company.

        :param before: the snapshot. Who was in it already stays, whatever happened to the contact since."""
        chosen = self.partner_id | self.guest_ids
        person = self.user_id
        if before:
            chosen -= before["partners"]
            person -= before["person"]
        if not self.env.su:
            chosen.check_access("read")
            person.check_access("read")
        for partner in chosen.sudo():
            # A branch has the contacts of the company above it
            mine = self.sudo().company_id.parent_ids
            if partner.company_id and partner.company_id not in mine:
                raise UserError(
                    self.env._("%s belongs to another company.", partner.name)
                )

    def _complete_contact(self):
        """What a colleague typed on the phone, on a contact that has none: the mail goes there.

        Not on somebody with a login: their address is where a new password goes."""
        self.ensure_one()
        partner = self.sudo().partner_id
        users = partner.with_context(active_test=False).user_ids
        if self.env.context.get("pan_online") or users:
            return
        missing = {
            field: self[field]
            for field in ("email", "phone")
            if self[field] and not partner[field]
        }
        if missing:
            partner.write(missing)

    def _before_change(self, vals):
        """Who is not in it any more is told, as it was. Their link stops."""
        self.ensure_one()
        booking = self.sudo()
        after = booking.new(
            {f: vals[f] for f in ("partner_id", "guest_ids") if f in vals},
            origin=booking,
        )
        partner, guests = after.partner_id._origin, after.guest_ids._origin
        email = vals["email"] if "email" in vals else self.email
        key = self._get_customer_key(partner, email)
        gone = booking.guest_ids - guests - partner
        if key != self._get_customer_key(booking.partner_id, self.email):
            booking.with_context(pan_raw=RAW).token = secrets.token_urlsafe(24)
            if partner != booking.partner_id:
                gone |= booking.partner_id - guests
        if gone and self._is_coming():
            booking.with_context(pan_was_booked=self.state == "booked")._mail_customers(
                "cancelled", gone, with_link=False
            )

    def _after_change(self, before, vals):
        self.ensure_one()
        self._check_chosen(before)
        self._complete_contact()
        if "places" in vals and self.line_ids and "resource_ids" not in vals:
            self._set_lines(self.line_ids.resource_id)
        if "resource_ids" in vals or "user_id" in vals:
            # Emptied by hand: it still happens somewhere
            self.with_context(pan_raw=RAW)._complete()
        if self._holds_time() and (
            not before["holds"] or before["takes"] != self._get_takes()
        ):
            self._check_free()
        self._sync_event(before["partners"])
        self._schedule_reminders()
        self._tell_change(before)

    def _tell_change(self, before):
        """One message each for one change. What is over, and coming or not coming, is no news for the customer."""
        self.ensure_one()
        if self.stop <= fields.Datetime.now():
            return
        booking = self.with_context(pan_was_booked=before["state"] == "booked").sudo()
        told = self.partner_id.browse()
        if before["state"] in OPEN:
            told = booking._tell_new_people(before)
        moved = before["moment"] != (self.start, self.stop)
        news = None
        if self.state == "cancelled":
            news = before["state"] != "cancelled" and "cancelled"
        elif self.state in OPEN and self.state != before["state"]:
            # Moved by the customer and to be confirmed again is more than moved
            coming_or_not = before["state"] in ("attended", "no_show")
            news = "moved" if coming_or_not and moved else self.state
            if coming_or_not and not moved and self.state == "booked":
                news = None
        elif self.state in OPEN and moved:
            news = "moved"
        if news:
            booking._tell(news, told)
        elif (
            before["person"] != self.user_id
            and self.state in OPEN
            and self.type_id.sudo().assign != "auto"
        ):
            # They chose who it is with
            everybody = booking.partner_id | booking.guest_ids
            booking._mail_customers(self.state, everybody - told)

    def _tell_new_people(self, before):
        """Who was not in it before has not heard of it: they hear what it is now, instead of what changed."""
        me = self.env["res.partner"]
        if not self.env.context.get("pan_online"):
            me = self.env.user.partner_id
        new = self.guest_ids - before["guests"]
        if before["customer"] != self._get_customer_key(self.partner_id, self.email):
            new |= self.partner_id
        if self.state in OPEN and new:
            # Nothing to take out of a calendar that it was never in
            self.with_context(pan_was_booked=False)._mail_customers(self.state, new)
        old_person, person = before["person"].partner_id, self.user_id.partner_id
        if old_person != person:
            self._notify(
                old_person - me, "other" if self.state in OPEN else "cancelled"
            )
            if self.state in OPEN:
                self._notify(person - me, self.state)
            new |= old_person | person
        return new
