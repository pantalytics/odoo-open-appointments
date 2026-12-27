# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.addons.pan_appointments.tests.common import at
from odoo.exceptions import AccessError
from odoo.fields import Command
from odoo.tests import tagged

from .common import ALL_SALES, SALES, USER, CrmCase


@tagged("post_install", "-at_install")
class TestOpportunity(CrmCase):
    """One opportunity for each booking of a type that says so."""

    def test_online(self):
        question = self.env["pan.appointment.question"].create(
            {
                "name": "Which rooms?",
                "question_type": "checkbox",
                "answer_ids": [Command.create({"name": n}) for n in ("Hall", "Attic")],
            }
        )
        why = self.env["pan.appointment.question"].create({"name": "Why?"})
        answers = [
            Command.create({"question_id": question.id, "value_answer_id": a.id})
            for a in question.answer_ids
        ]
        answers.append(
            Command.create({"question_id": why.id, "value_text": "<b>Old</b>"})
        )
        booking = self._online(phone="0123 456", answer_ids=answers)
        lead = booking.opportunity_id
        self.assertEqual(lead.type, "opportunity")
        self.assertEqual(lead.name, "Carla, Advice")
        self.assertEqual(lead.partner_id, self.customer)
        self.assertEqual(lead.email_from, "carla@example.com")
        self.assertEqual((lead.user_id, lead.team_id), (self.ann, self.team))
        self.assertEqual(lead.company_id, booking.company_id)
        for text in ("Which rooms?", "Hall, Attic", "&lt;b&gt;Old", "0123 456"):
            self.assertIn(text, lead.description)
        # What a visitor types does not change a contact
        self.assertFalse(self.customer.phone)
        self.assertEqual(self.customer.name, "Carla Customer")
        self.assertEqual(booking.event_id.opportunity_id, lead)
        self.assertEqual(lead.pan_booking_ids, booking)
        notes = self._notes(lead)
        self.assertEqual(len(notes), 1)
        self.assertIn("Booked", notes[0])
        # The salesperson is told once, as the person of the appointment
        self.assertEqual(len(self._mails(self.ann.partner_id)), 1)
        self.assertNotIn(self.env.user.partner_id, lead.message_partner_ids)

    def test_off(self):
        self.kind.create_opportunity = False
        booking = self._online()
        self.assertFalse(booking.opportunity_id)
        self.kind.create_opportunity = True
        booking._move_online(at(2, 9), self.ann)
        self.assertFalse(booking.opportunity_id, "Made before it was switched on")

    def test_moved_and_cancelled_is_told(self):
        booking = self._online()
        lead = booking.opportunity_id
        booking._move_online(at(2, 9), self.ann)
        booking._cancel("Too <i>dear</i>")
        booked, moved, cancelled = self._notes(lead)
        self.assertIn("Moved", moved)
        self.assertIn("10:00", moved)
        self.assertIn("Cancelled", cancelled)
        self.assertIn("&lt;i&gt;dear", cancelled)
        self.assertEqual(lead.message_ids[0].author_id, self.customer)
        booking.with_context(pan_online=False).action_book_again()
        self.assertEqual(booking.opportunity_id, lead)
        self.assertEqual(len(self._notes(lead)), 4)
        booking.note = "Nothing"
        self.assertEqual(len(self._notes(lead)), 4)

    def test_confirmed_by_hand(self):
        self.kind.auto_confirm = False
        booking = self._online()
        self.assertFalse(booking.opportunity_id)
        booking = booking.with_context(pan_online=False)
        booking.with_user(self.ann).action_confirm()
        lead = booking.opportunity_id
        self.assertTrue(lead)
        self.assertEqual(len(self._notes(lead)), 1)
        booking.with_user(self.ann).action_confirm()
        # Moved by the customer: it waits again, and belongs to the same one
        booking.with_context(pan_online=True)._move_online(at(2, 9), self.ann)
        self.assertEqual(booking.state, "request")
        booking.with_user(self.ann).action_confirm()
        self.assertEqual(booking.opportunity_id, lead)
        self.assertEqual(len(self._notes(lead)), 3)
        refused = self._online(start=at(2, 10))
        refused._cancel()
        self.assertFalse(refused.opportunity_id)

    def test_deleted_is_not_made_again(self):
        booking = self._online()
        booking.opportunity_id.unlink()
        self.assertTrue(booking.exists())
        booking._cancel()
        booking.with_context(pan_online=False).action_book_again()
        self.assertFalse(booking.opportunity_id)

    def test_resource(self):
        room = self._resource()
        kind = self._type(
            create_opportunity=True,
            based_on="resources",
            user_ids=[],
            user_id=self.bob.id,
            resource_ids=[Command.set(room.ids)],
            team_id=self.team.id,
        )
        lead = self._online(kind).opportunity_id
        self.assertEqual((lead.user_id, lead.team_id), (self.bob, self.team))

    def test_never_in_the_way_of_a_booking(self):
        """A person who is not in the company, and a contact that went to another one."""
        company = self.env["res.company"].create({"name": "Other"})
        self.kind.user_id = self.bob
        self.kind.auto_confirm = False
        booking = self._online()
        self.customer.company_id = company
        self.ann.write(
            {"company_ids": [Command.set(company.ids)], "company_id": company.id}
        )
        booking.action_confirm()
        lead = booking.opportunity_id
        self.assertEqual((lead.user_id, lead.partner_id.id), (self.bob, False))
        self.assertEqual(lead.email_from, "carla@example.com")
        self.bob.active = False
        self.customer.company_id = False
        booking = self._online(start=at(2, 9))
        booking.action_confirm()
        self.assertFalse(booking.opportunity_id.user_id)

    def test_somebody_without_crm(self):
        """The one who answers the phone books, and sees nothing of the opportunity."""
        planner = self._user("planner", USER)
        booking = (
            self.env["pan.appointment.booking"]
            .with_user(planner)
            .with_context(
                default_name="Sent along",
                default_stage_id=1,
                default_user_id=self.bob.id,
                default_opportunity_id=self._lead().id,
            )
            .create(
                {
                    "type_id": self.kind.id,
                    "contact_name": "New",
                    "email": "new@example.com",
                    "start": at(2, 8),
                    "user_id": self.ann.id,
                }
            )
        )
        lead = booking.sudo().opportunity_id
        self.assertEqual(lead.name, "New, Advice")
        self.assertEqual(lead.user_id, self.ann)
        self.assertEqual(booking.event_id.sudo().opportunity_id, lead)
        self.assertEqual(
            self.env["res.partner"].search_count([("email", "=", "new@example.com")]), 1
        )
        with self.assertRaises(AccessError):
            booking.opportunity_id
        booking.write({"start": at(2, 9)})
        booking._cancel()
        self.assertEqual(len(self._notes(lead)), 3)

    def test_nobody_points_it_somewhere(self):
        seller = self._user("seller", f"{USER},{SALES}")
        lead = self._lead()
        booking = self._book().with_user(seller)
        for value in (lead.id, False):
            with self.assertRaises(AccessError):
                booking.opportunity_id = value
        Booking = self.env["pan.appointment.booking"].with_user(seller)
        vals = {"type_id": self.kind.id, "partner_id": self.customer.id}
        with self.assertRaises(AccessError):
            Booking.create({**vals, "start": at(3, 8), "opportunity_id": lead.id})
        booking = Booking.with_context(default_opportunity_id=lead.id).create(
            {**vals, "start": at(3, 9)}
        )
        self.assertNotEqual(booking.sudo().opportunity_id, lead)

    def test_merged(self):
        """Also with an appointment that is cancelled, and by somebody who does not see the appointments."""
        first = self._online()
        second = self._online(start=at(2, 9))
        second._cancel()
        seller = self._user("seller", ALL_SALES)
        leads = first.opportunity_id | second.opportunity_id
        lead = leads.with_user(seller).merge_opportunity()
        self.assertEqual(len(leads.exists()), 1)
        self.assertEqual((first | second).opportunity_id, lead.sudo())
        self.assertEqual((first | second).event_id.opportunity_id, lead.sudo())

    def test_imported(self):
        """The meeting from Enterprise knows its opportunity. Nothing new is made, nor said."""
        lead = self._lead()
        event = self.env["calendar.event"].create(
            {
                "name": "Old",
                "start": at(3, 8),
                "stop": at(3, 9),
                "opportunity_id": lead.id,
            }
        )
        before = len(lead.message_ids)
        Booking = self.env["pan.appointment.booking"]
        vals = {
            "type_id": self.kind.id,
            "partner_id": self.customer.id,
            "user_id": self.ann.id,
        }
        booking, plain = Booking.with_context(pan_appointment_import=True).create(
            [
                {**vals, "start": at(3, 8), "event_id": event.id},
                {**vals, "start": at(4, 8)},
            ]
        )
        self.assertEqual(booking.opportunity_id, lead)
        self.assertFalse(plain.opportunity_id)
        self.assertEqual(len(lead.message_ids), before)
        booking.with_context(pan_appointment_import=False).start = at(3, 9)
        self.assertEqual(event.opportunity_id, lead)
        self.assertEqual(len(lead.message_ids), before + 1)

    def test_moved_in_google(self):
        booking = self._online()
        lead = booking.opportunity_id
        if "google_id" not in booking.event_id._fields:
            booking.event_id.start = at(2, 9)
        else:
            booking.event_id.google_id = "x"
            booking.event_id.with_context(dont_notify=True).write(
                {"start": at(2, 9), "stop": at(2, 10)}
            )
        self.assertIn("Moved", self._notes(lead)[-1])
        self.assertEqual(booking.event_id.opportunity_id, lead)

    def test_copy(self):
        booking = self._online()
        self.assertFalse(
            booking.copy({"start": at(5, 8), "stop": at(5, 9)}).opportunity_id
            == booking.opportunity_id
        )
        self.assertTrue(self.kind.copy().create_opportunity)
