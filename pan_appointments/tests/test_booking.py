# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from freezegun import freeze_time

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Command
from odoo.tests import Form, tagged

from .common import AppointmentCase, at


@tagged("post_install", "-at_install")
class TestBooking(AppointmentCase):
    def test_form(self):
        form = Form(self.env["pan.appointment.booking"])
        form.type_id = self.kind
        form.partner_id = self.customer
        form.start = at(2, 8)
        self.assertEqual(form.stop, at(2, 9))
        form.user_id = self.ann
        booking = form.save()
        self.assertEqual(
            (booking.contact_name, booking.email),
            ("Carla Customer", "carla@example.com"),
        )
        self.assertEqual(booking.state, "booked")
        self.assertTrue(booking.event_id)

    def test_form_move_keeps_the_length(self):
        booking = self._book(stop=at(2, 10))
        with Form(booking) as form:
            form.start = at(3, 8)
        self.assertEqual(booking.stop, at(3, 10))

    def test_write_start_keeps_the_length(self):
        booking = self._book(stop=at(2, 10))
        booking.start = at(3, 8)
        self.assertEqual(booking.stop, at(3, 10))

    def test_somebody_is_chosen(self):
        self.assertEqual(self._book().user_id, self.ann)

    def test_new_customer_new_address(self):
        booking = self._book()
        booking.partner_id = self.other
        self.assertEqual(
            (booking.contact_name, booking.email), ("Olaf Other", "olaf@example.com")
        )
        self.assertIn("Olaf Other", booking.event_id.name)

    def test_imported_link_and_type(self):
        env = self.env(context={**self.env.context, "pan_appointment_import": True})
        booking = env["pan.appointment.booking"].create(
            {
                "type_id": self.kind.id,
                "partner_id": self.customer.id,
                "start": at(2, 8),
                "stop": at(2, 9),
                "token": "a link that customers have",
            }
        )
        self.assertEqual(booking.token, "a link that customers have")
        mine = self._book(start=at(4, 8), token="chosen")
        self.assertNotEqual(mine.token, "chosen")
        kind = env["pan.appointment.type"].create({"name": "Old"})
        self.assertFalse(kind.slot_ids)
        self.assertFalse(kind.user_ids)
        self.assertFalse(self._type(category="custom", slot_ids=[]).slot_ids)
        fixed = self.env["pan.appointment.type"].create(
            {"name": "Once", "category": "custom"}
        )
        self.assertFalse(fixed.slot_ids)

    def test_attended_only_after_the_start(self):
        booking = self._book()
        with self.assertRaises(UserError):
            booking.action_attended()
        with freeze_time(at(2, 8, 5)):
            booking.action_attended()
            self.assertEqual(booking.state, "attended")
            booking.action_no_show()
            self.assertEqual(booking.state, "no_show")

    def test_cancelled_is_not_attended(self):
        booking = self._book()
        booking._cancel()
        with freeze_time(at(2, 8, 5)), self.assertRaises(UserError):
            booking.action_attended()

    def test_cancel_with_a_reason(self):
        booking = self._book()
        action = booking.action_cancel()
        wizard = (
            self.env["pan.appointment.cancel"]
            .with_context(**action["context"])
            .create({"reason": "Closed"})
        )
        wizard.action_apply()
        self.assertEqual(
            (booking.state, booking.cancel_reason), ("cancelled", "Closed")
        )
        self.assertFalse(booking.event_id.active)

    def test_cancel_two_in_different_states(self):
        first, second = self._book(), self._book(start=at(2, 9))
        first._cancel("First")
        (first | second)._cancel("Second")
        self.assertEqual(first.cancel_reason, "First")
        self.assertEqual(second.cancel_reason, "Second")

    def test_another_type_is_another_appointment(self):
        booking = self._book()
        with self.assertRaises(UserError):
            booking.with_user(self.env.ref("base.user_admin")).type_id = self._type(
                name="Other"
            )

    def test_copy_is_a_new_appointment(self):
        booking = self._book()
        copy = booking.copy({"start": at(2, 9), "stop": at(2, 10)})
        self.assertNotEqual(copy.token, booking.token)
        self.assertNotEqual(copy.event_id, booking.event_id)
        with self.assertRaises(UserError):
            booking.copy()

    def test_delete_takes_the_meeting_along(self):
        bookings = self._book() | self._book(start=at(2, 9))
        events = bookings.event_id
        bookings._cancel()
        bookings.unlink()
        self.assertFalse(events.exists())

    def test_type_with_bookings_is_not_deleted(self):
        self._book()
        with self.assertRaises(UserError):
            self.kind.unlink()

    def test_merge_of_contacts(self):
        booking = self._book()
        answer = self.env["pan.appointment.question"].create({"name": "What?"})
        booking.answer_ids = [
            Command.create({"question_id": answer.id, "value_text": "This"})
        ]
        self.env["base.partner.merge.automatic.wizard"]._merge(
            (self.customer | self.other).ids, self.other
        )
        self.assertEqual(booking.partner_id, self.other)
        self.assertEqual(booking.answer_ids.partner_id, self.other)

    def test_question_with_answers_is_not_deleted(self):
        question = self.env["pan.appointment.question"].create(
            {
                "name": "What?",
                "question_type": "radio",
                "answer_ids": [Command.create({"name": n}) for n in "ab"],
            }
        )
        self._book(
            answer_ids=[
                Command.create(
                    {
                        "question_id": question.id,
                        "value_answer_id": question.answer_ids[0].id,
                    }
                )
            ]
        )
        with self.assertRaises(UserError):
            question.unlink()
        with self.assertRaises(UserError):
            question.answer_ids[0].unlink()
        question.answer_ids[1].unlink()

    def test_choice_of_another_question(self):
        first, second = self.env["pan.appointment.question"].create(
            [
                {
                    "name": n,
                    "question_type": "radio",
                    "answer_ids": [Command.create({"name": n})],
                }
                for n in "ab"
            ]
        )
        with self.assertRaises(ValidationError):
            self._book(
                answer_ids=[
                    Command.create(
                        {
                            "question_id": first.id,
                            "value_answer_id": second.answer_ids.id,
                        }
                    )
                ]
            )

    def test_question_needs_choices(self):
        with self.assertRaises(ValidationError):
            self.env["pan.appointment.question"].create(
                {"name": "What?", "question_type": "select"}
            )

    def test_move_or_cancel_limit(self):
        self.kind.min_cancellation_hours = 2
        booking = self._book()
        with freeze_time(at(2, 5, 59)):
            self.assertTrue(booking._can_change())
        with freeze_time(at(2, 6)):
            self.assertFalse(booking._can_change())

    def test_moving_a_type_confirmed_by_hand_asks_again(self):
        self.kind.auto_confirm = False
        booking = self._online()
        booking.action_confirm()
        booking._move_online(at(2, 9), self.ann)
        self.assertEqual(booking.state, "request")

    def test_moving_to_the_same_time_changes_nothing(self):
        self.kind.auto_confirm = False
        booking = self._online()
        booking.action_confirm()
        booking._move_online(at(2, 8), self.ann)
        self.assertEqual(booking.state, "booked")

    def test_nothing_else_at_this_time_is_told(self):
        self.env["calendar.event"].create(
            {"name": "Dentist", "start": at(2, 8), "stop": at(2, 9), "user_id": self.ann.id,
             "partner_ids": [Command.set(self.ann.partner_id.ids)]}
        )  # fmt: skip
        booking = self._book(user_id=self.ann.id)
        self.assertEqual(booking.warning, "Ann has something else at this time.")

    def test_outside_the_opening_hours_is_told(self):
        booking = self._book(user_id=self.ann.id)
        self.assertFalse(booking.warning)
        booking.write({"start": at(3, 2)})
        self.assertEqual(booking.warning, "Outside the opening hours.")

    def test_archived_colleague_keeps_the_hours(self):
        """Without anybody they would read as the hours of everybody."""
        slot = self.kind.slot_ids[0]
        slot.user_ids = self.bob
        self.bob.active = False
        self.env.invalidate_all()
        self.assertEqual(slot.user_ids, self.bob)

    def test_old_bookings_can_be_put_in(self):
        """What is over is put in without a check, twice at the same time if need be."""
        old = [self._book(start=at(1, 5)) for _n in range(2)]
        self.assertEqual(len(old), 2)

    def test_import(self):
        env = self.env(context={**self.env.context, "pan_appointment_import": True})
        vals = {
            "type_id": self.kind.id,
            "partner_id": self.customer.id,
            "user_id": self.ann.id,
            "start": at(2, 8),
            "stop": at(2, 9),
        }
        bookings = env["pan.appointment.booking"].sudo().create([vals, vals])
        self.assertFalse(bookings.event_id)
        self.assertFalse(
            self.env["mail.mail"].search(
                [("model", "=", bookings._name), ("res_id", "in", bookings.ids)]
            )
        )
        # Without superuser it means nothing
        user = self._user("planner", "pan_appointments.group_user")
        with self.assertRaises(UserError):
            env(user=user)["pan.appointment.booking"].create(
                {**vals, "partner_id": self.other.id}
            )

    def test_link_with_some(self):
        self.kind.user_ids |= self.bob
        link = self.env["pan.appointment.invite"].create(
            {
                "type_ids": [Command.set(self.kind.ids)],
                "choice": "some",
                "user_ids": [Command.set(self.bob.ids)],
            }
        )
        self.assertEqual(link._get_who(self.kind), self.bob)
        with self.assertRaises(ValidationError):
            link.user_ids = self.env.user

    def test_link_code(self):
        link = self.env["pan.appointment.invite"].create(
            {"type_ids": [Command.set(self.kind.ids)]}
        )
        self.assertTrue(link.url.endswith(f"/book/{link.short_code}"))
        for code in ("a/b", "ab", "a b c", "../../web"):
            with self.assertRaises(ValidationError), self.cr.savepoint():
                link.short_code = code

    def test_share_twice_is_one_link(self):
        first = self.kind.action_share()["res_id"]
        self.assertEqual(self.kind.action_share()["res_id"], first)
        self.assertNotEqual(
            (self.kind | self._type(name="B")).action_share()["res_id"], first
        )

    def test_confirm_twice(self):
        self.kind.auto_confirm = False
        booking = self._online()
        booking.action_confirm()
        booking.action_confirm()
        self.assertEqual(booking.state, "booked")

    def test_refused_in_words(self):
        """The web client shows the text of a UserError itself, and "something went wrong" for a class of ours."""
        self._book()
        with self.assertRaises(UserError) as error:
            self._book(partner_id=self.other.id)
        self.assertIs(type(error.exception), UserError)

    def _phone_form(self):
        form = Form(self.env["pan.appointment.booking"])
        form.type_id = self.kind
        form.start = at(2, 8)
        return form

    def test_typed_before_the_customer_was_made(self):
        tess = self.env["res.partner"].create({"name": "Tess"})
        form = self._phone_form()
        form.email = "tess@example.com"
        form.phone = "0612345678"
        form.partner_id = tess
        form.type_id = self._type(name="Other", user_ids=[Command.set(self.bob.ids)])
        form.user_id = self.bob
        self.assertEqual(form.contact_name, "Tess")
        booking = form.save()
        self.assertEqual(
            (booking.email, booking.phone), ("tess@example.com", "0612345678")
        )
        self.assertEqual((tess.email, tess.phone), (booking.email, booking.phone))

    def test_address_of_another_customer_is_not_kept(self):
        tess = self.env["res.partner"].create({"name": "Tess"})
        form = self._phone_form()
        form.partner_id = self.customer
        self.assertTrue(form.email)
        form.partner_id = tess
        self.assertFalse(form.email)

    def test_minutes_typed_as_hours(self):
        with self.assertRaises(ValidationError):
            self.kind.duration = 45

    def test_confirm_in_a_list(self):
        """Only what waits for it."""
        self.kind.auto_confirm = False
        waiting = self._online()
        gone = self._online(start=at(2, 9), partner_id=self.other.id)
        gone._cancel()
        (waiting | gone).action_confirm()
        self.assertEqual((waiting.state, gone.state), ("booked", "cancelled"))

    def test_attended_whatever_the_capacity_is_now(self):
        self.kind.write({"manage_capacity": True, "user_capacity": 2})
        bookings = self._book() | self._book(partner_id=self.other.id)
        self.kind.user_capacity = 1
        bookings[0].contact_name = "Zed"
        with freeze_time(at(2, 8, 5)):
            bookings.action_attended()
        self.assertEqual(set(bookings.mapped("state")), {"attended"})
        with self.assertRaises(UserError):
            bookings[0].start = at(2, 8, 5)

    def test_not_mine(self):
        booking = self._book().with_user(self.bob)
        for name in ("action_confirm", "action_cancel"):
            with self.assertRaises(AccessError):
                getattr(booking, name)()
