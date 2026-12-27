# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.addons.pan_appointments.tests.common import at
from odoo.exceptions import AccessError, UserError
from odoo.fields import Command
from odoo.tests import Form, tagged

from .common import TimelineCase


@tagged("post_install", "-at_install")
class TestTimeline(TimelineCase):
    """What a drag does: the same as the form, and never over the change of somebody else."""

    def test_move_tells_the_customer(self):
        booking = self._book()
        self._mark()
        self._drag(
            booking, {"start": "2027-03-02 10:00:00", "stop": "2027-03-02 11:00:00"}
        )
        self.assertEqual(booking.start, at(2, 10))
        self.assertEqual(booking.event_id.start, at(2, 10))
        self.assertEqual(len(self._mails(self.customer)), 1)

    def test_resize(self):
        booking = self._book()
        self._drag(booking, {"stop": "2027-03-02 10:00:00"})
        self.assertEqual((booking.start, booking.stop), (at(2, 8), at(2, 10)))

    def test_to_another_person(self):
        booking = self._book()
        self._mark()
        self._drag(booking, {"user_id": self.bob.id})
        self.assertEqual(booking.event_id.user_id, self.bob)
        self.assertTrue(self._mails(self.ann.partner_id))
        self.assertTrue(self._mails(self.bob.partner_id))

    def test_taken(self):
        self._book(partner_id=self.other.id, start=at(2, 10))
        booking = self._book()
        self._mark()
        with (
            self.assertRaisesRegex(UserError, "Ann has another appointment"),
            self.cr.savepoint(),
        ):
            self._drag(
                booking,
                {"start": "2027-03-02 10:00:00", "stop": "2027-03-02 11:00:00"},
            )
        self.env.invalidate_all()
        self.assertEqual(booking.start, at(2, 8))
        self.assertFalse(self._mails(self.customer))

    def test_taken_table(self):
        self._dine(self.four, 4, partner_id=self.other.id)
        booking = self._dine(self.two)
        with self.assertRaisesRegex(UserError, "Four is taken"):
            self._drag(booking, {"resource_ids": [(3, self.two.id), (4, self.four.id)]})

    def test_swap_one_of_two_tables(self):
        booking = self._dine(self.two | self.four, 5)
        self._drag(booking, {"resource_ids": [(3, self.two.id), (4, self.eight.id)]})
        self.assertEqual(booking.resource_ids, self.four | self.eight)
        self.assertEqual(sum(booking.line_ids.mapped("capacity_reserved")), 5)
        # Two and Four at another time move together
        self._drag(
            booking, {"start": "2027-03-02 10:00:00", "stop": "2027-03-02 11:00:00"}
        )
        self.assertEqual(set(booking.line_ids.mapped("start")), {at(2, 10)})
        self.assertEqual(booking.resource_ids, self.four | self.eight)

    def test_changed_meanwhile(self):
        booking = self._book()
        seen = self._seen(booking)
        booking.start = at(2, 9)
        with self.assertRaisesRegex(UserError, "Somebody changed this"):
            self._drag(booking, {"user_id": self.bob.id}, seen=seen)
        self.assertEqual(booking.user_id, self.ann)

    def test_tables_changed_meanwhile(self):
        booking = self._dine(self.two)
        seen = self._seen(booking)
        booking.resource_ids = self.four
        with self.assertRaisesRegex(UserError, "Somebody changed this"):
            self._drag(booking, {"stop": "2027-03-02 10:00:00"}, seen=seen)

    def test_cancelled_meanwhile(self):
        booking = self._book()
        seen = self._seen(booking)
        booking.state = "cancelled"
        with self.assertRaisesRegex(UserError, "closed or cancelled"):
            self._drag(booking, {"stop": "2027-03-02 10:00:00"}, seen=seen)

    def test_employee_moves_nothing(self):
        booking = self._book()
        with self.assertRaises(AccessError):
            self._drag(booking, {"stop": "2027-03-02 10:00:00"}, user=self.ann)
        arch = (
            self.env["pan.appointment.booking"]
            .with_user(self.ann)
            .get_view(view_type="pan_gantt")["arch"]
        )
        self.assertIn('edit="False"', arch)
        self.assertIn('create="False"', arch)

    def test_only_the_manager_closes(self):
        def arch(user):
            view = self.env.ref("pan_appointments_timeline.booking_timeline_resources")
            Booking = self.env["pan.appointment.booking"].with_user(user)
            return Booking.get_view(view.id, "pan_gantt")["arch"]

        self.assertIn("<button", arch(self.boss))
        self.assertNotIn("<button", arch(self.desk))

    # The form of an empty spot

    def _new(self, scale="day", **defaults):
        context = {f"default_{name}": value for name, value in defaults.items()}
        Booking = self.env["pan.appointment.booking"].with_user(self.desk)
        return Form(Booking.with_context(pan_gantt_scale=scale, **context))

    def test_new_with_one_type(self):
        """What was drawn stays: 9:00 to 11:00, where the type takes an hour."""
        with self._new(
            user_id=self.ann.id,
            start="2027-03-02 08:00:00",
            stop="2027-03-02 10:00:00",
        ) as form:
            self.assertEqual(form.type_id, self.kind)
            form.partner_id = self.customer
        booking = form.record
        self.assertEqual((booking.start, booking.stop), (at(2, 8), at(2, 10)))
        self.assertEqual(booking.user_id, self.ann)

    def test_new_on_a_table(self):
        with self._new(
            resource_ids=[(4, self.four.id)], start="2027-03-02 08:00:00"
        ) as form:
            self.assertEqual(form.type_id, self.dinner)
            self.assertEqual(form.stop, at(2, 9))
            form.partner_id = self.customer
            form.places = 3
        self.assertEqual(form.record.resource_ids, self.four)
        self.assertEqual(form.record.line_ids.capacity_reserved, 3)

    def test_new_with_two_types(self):
        self._type(name="Long", duration=2)
        with self._new(user_id=self.ann.id, start="2027-03-02 08:00:00") as form:
            self.assertFalse(form.type_id)
            form.type_id = self.kind
            self.assertEqual(form.stop, at(2, 9))
            form.partner_id = self.customer

    def test_new_on_a_day_starts_when_it_opens(self):
        self.kind.slot_ids.write({"start_hour": 11})
        form = self._new("week", user_id=self.ann.id, start="2027-03-02 08:00:00")
        self.assertEqual(form.start, at(2, 10))
        # In the hour of that day after the clock changed
        form = self._new("week", user_id=self.ann.id, start="2027-03-30 07:00:00")
        self.assertEqual(form.start, at(30, 9))

    def test_the_table_does_not_stay_behind(self):
        with self._new(
            resource_ids=[(4, self.four.id)], start="2027-03-02 08:00:00"
        ) as form:
            form.type_id = self.kind
            form.user_id = self.ann
            form.partner_id = self.customer
        self.assertFalse(form.record.line_ids)

    def test_close_from_a_stretch(self):
        context = {
            "default_resource_ids": [Command.set(self.four.ids)],
            "default_start": "2027-03-02 10:00:00",
            "default_stop": "2027-03-02 11:00:00",
        }
        Close = self.env["pan.appointment.close"].with_user(self.boss)
        form = Form(Close.with_context(**context))
        form.reason = "Broken leg"
        form.save().action_apply()
        info = self._load("resource_ids")["info"]
        closed = [x for x in info[self.four.id]["unavailable"] if x[2]]
        self.assertEqual(closed, [(at(2, 10), at(2, 11), "Closed")])
        self.assertFalse([x for x in info[self.two.id]["unavailable"] if x[2]])
