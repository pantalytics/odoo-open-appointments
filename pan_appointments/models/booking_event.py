# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import SUPERUSER_ID, fields, models

from .booking import OPEN, RAW


class AppointmentBooking(models.Model):
    """Every booking is a meeting in Odoo's calendar too: for the person, the reminders and a linked calendar."""

    _inherit = "pan.appointment.booking"

    def _get_event_partners(self):
        """The person, and a customer or guest who is a colleague. Not the others: Google and Outlook would invite them
        next to our own mail, for a request too, and show every guest who else comes."""
        self.ensure_one()
        colleagues = (self.partner_id | self.guest_ids).filtered(
            lambda p: any(not u.share for u in p.user_ids)
        )
        return self.user_id.partner_id | colleagues

    def _get_event_values(self):
        self.ensure_one()
        return {
            "name": self.with_context(lang=self.user_id.lang or None).display_name,
            "start": self.start,
            "stop": self.stop,
            "allday": False,
            "user_id": self.user_id.id,
            "partner_ids": [fields.Command.set(self._get_event_partners().ids)],
            "location": self.type_id._get_location() or False,
            "alarm_ids": [
                fields.Command.set(
                    self.type_id.reminder_ids.ids if self.state == "booked" else []
                )
            ],
        }

    def _get_event_model(self, person):
        """As the person: a linked Google or Outlook calendar is theirs, not that of who books. Odoo's own mails about
        it stay home: ours say more."""
        return (
            self.env["calendar.event"]
            .with_user(person.id or SUPERUSER_ID)
            .sudo()
            .with_context(
                pan_from_booking=RAW,
                no_mail_to_attendees=True,
                skip_attendee_notification=True,
                skip_contact_description=True,
                mail_create_nolog=True,
                mail_create_nosubscribe=True,
                mail_notrack=True,
                default_res_model=False,
                default_res_id=False,
                default_partner_ids=False,
                active_model=False,
                active_id=False,
            )
        )

    def _sync_event(self, before=None):
        """Make the meeting the same as the booking. ``before``: who were in it because of the booking."""
        for booking in self.sudo():
            Event = booking._get_event_model(booking.user_id)
            event = Event.browse(booking.event_id.id)
            if booking.state == "cancelled":
                if event.active:
                    event.write({"active": False})
                continue
            values = booking._get_event_values()
            others = event.partner_ids - booking._get_booking_partners()
            others -= before or others.browse()
            if event and event.user_id != booking.user_id and event._pan_is_linked():
                # It is in the calendar of somebody else, and cannot be handed over there
                # The customer has the link of the video call already
                if event.videocall_source == "discuss" and event.videocall_location:
                    for field in ("access_token", "videocall_location"):
                        values[field] = event[field]
                    values["videocall_channel_id"] = event.videocall_channel_id.id
                booking._get_event_model(event.user_id).browse(event.id).unlink()
                event = Event
            if others:
                # Somebody a colleague added to the meeting stays
                partners = others | booking._get_event_partners()
                values["partner_ids"] = [fields.Command.set(partners.ids)]
            if not event:
                event = Event.create(values)
                if booking.type_id.videocall == "discuss" and not values.get(
                    "videocall_location"
                ):
                    event._set_discuss_videocall_location()
                booking.event_id = event.id
            else:
                changed = {
                    name: value
                    for name, value in values.items()
                    if self._differs(event, name, value)
                }
                if not event.active:
                    changed["active"] = True
                if changed:
                    event.write(changed)
            booking._sync_attendees(event)

    def _differs(self, event, name, value):
        field = event._fields[name]
        if field.type == "many2many":
            return set(value[0][2]) != set(event[name].ids)
        if field.type == "many2one":
            return event[name].id != value
        return event[name] != value

    def _sync_attendees(self, event):
        """The customer said yes by booking, the person by confirming."""
        self.ensure_one()
        known = (
            not self.partner_id.user_ids.filtered(lambda u: not u.share)
            or self.env.user in self.partner_id.user_ids
            or not self.env.context.get("pan_online")
        )
        for attendee in event.attendee_ids:
            state = attendee.state
            if attendee.partner_id == self.user_id.partner_id:
                state = "accepted" if self.state != "request" else "needsAction"
            elif attendee.partner_id == self.partner_id and known:
                state = "accepted"
            if state != attendee.state:
                attendee.state = state

    # The other way around: somebody changed the meeting

    def _check_meeting(self):
        """In the calendar everybody may change every meeting. Not one with a customer."""
        self.filtered(lambda b: b.state in OPEN).sudo(False)._check_handle()

    def _event_moved(self):
        """A meeting that somebody dragged in the calendar, or moved in a linked one, takes the booking along."""
        for booking in self._as_app():
            event = booking.event_id
            start, stop = event.start, event.stop
            if event.allday or start == booking.start and stop == booking.stop:
                continue
            before = booking._get_snapshot()
            if self.env.context.get("dont_notify") and event._pan_is_linked():
                # From Google or Outlook: it happened already, refusing it only breaks the synchronization
                booking.with_context(pan_appointment_import=True).write(
                    {"start": start, "stop": stop}
                )
                booking._schedule_reminders()
                booking._tell_change(before)
            else:
                booking.with_context(pan_from_event=True).write(
                    {"start": start, "stop": stop}
                )

    def _event_gone(self):
        self._as_app().filtered(lambda b: b.state in OPEN).write({"state": "cancelled"})
