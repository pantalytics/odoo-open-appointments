# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Command
from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import AppointmentCase, at


@tagged("post_install", "-at_install")
class TestRights(AppointmentCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.planner = cls._user("planner", "pan_appointments.group_user")
        cls.boss = cls._user("boss", "pan_appointments.group_manager")
        cls.mine = cls._book()
        cls.yours = cls._book(user_id=cls.bob.id)

    def test_employee_sees_own(self):
        Booking = self.env["pan.appointment.booking"].with_user(self.ann)
        self.assertEqual(Booking.search([]), self.mine)
        with self.assertRaises(AccessError):
            self.yours.with_user(self.ann).contact_name
        with self.assertRaises(AccessError):
            self.mine.with_user(self.ann).write({"note": "x"})
        with self.assertRaises(AccessError):
            self.mine.with_user(self.ann).token

    def test_employee_handles_own(self):
        self.mine.with_user(self.ann).action_cancel()
        wizard = self.env["pan.appointment.cancel"].with_user(self.ann)
        wizard.create({"booking_ids": [Command.set(self.mine.ids)]}).action_apply()
        self.assertEqual(self.mine.state, "cancelled")
        with self.assertRaises(AccessError):
            wizard.create({"booking_ids": [Command.set(self.yours.ids)]}).action_apply()
        self.assertEqual(self.yours.state, "booked")

    def test_responsible_without_a_person(self):
        room = self._resource()
        kind = self._type(
            based_on="resources", user_ids=[], resource_ids=[Command.set(room.ids)]
        )
        booking = self._online(kind, at(2, 9))
        self.assertIn(
            booking, self.env["pan.appointment.booking"].with_user(self.ann).search([])
        )
        self.assertNotIn(
            booking, self.env["pan.appointment.booking"].with_user(self.bob).search([])
        )

    def test_user_handles_all(self):
        self.yours.with_user(self.planner).write({"start": at(3, 8)})
        booking = (
            self.env["pan.appointment.booking"]
            .with_user(self.planner)
            .create(
                {
                    "type_id": self.kind.id,
                    "partner_id": self.customer.id,
                    "start": at(4, 8),
                }
            )
        )
        self.assertTrue(booking.event_id)
        self.assertIn("/appointments/booking/", booking.url)
        with self.assertRaises(AccessError):
            booking.unlink()
        booking._cancel()
        booking.with_user(self.boss).unlink()

    def test_user_makes_own_types_only(self):
        Type = self.env["pan.appointment.type"].with_user(self.planner)
        kind = Type.create({"name": "Mine", "category": "anytime"})
        kind.name = "Ours"
        with self.assertRaises(UserError):
            kind.is_published = True
        with self.assertRaises(AccessError):
            Type.create({"name": "All week"})
        with self.assertRaises(AccessError):
            self.kind.with_user(self.planner).name = "x"
        with self.assertRaises(AccessError):
            self.kind.slot_ids[0].with_user(self.planner).start_hour = 8

    def test_manager_makes_and_renames_a_table(self):
        """The name is that of Odoo's resource, which only an HR officer may write."""
        Resource = self.env["pan.appointment.resource"]
        table = Resource.with_user(self.boss).create({"name": "Terrace", "capacity": 4})
        table.write({"name": "Terrace 1", "capacity": 6})
        self.assertEqual((table.resource_id.name, table.capacity), ("Terrace 1", 6))
        self.assertFalse(table.resource_calendar_id)
        table.active = False
        self.assertFalse(table.resource_id.active)
        for values in ({"name": "x"}, {"capacity": 1}):
            with self.assertRaises(AccessError):
                table.with_user(self.planner).write(values)
        with self.assertRaises(AccessError):
            Resource.with_user(self.planner).create({"name": "x"})
        company = self.env["res.company"].create({"name": "Other"})
        with self.assertRaises(AccessError):
            table.with_user(self.boss).company_id = company
        person = self.env["resource.resource"].create({"name": "Ann"})
        with self.assertRaises(AccessError):
            Resource.with_user(self.boss).create(
                {"name": "x", "resource_id": person.id}
            )

    def test_default_does_not_publish(self):
        Type = self.env["pan.appointment.type"].with_user(self.planner)
        with self.assertRaises(UserError):
            Type.with_context(default_is_published=True).create(
                {"name": "Mine", "category": "anytime"}
            )

    def test_meeting_of_somebody_else(self):
        """The booking writes its meeting as superuser."""
        secret = self.env["calendar.event"].create(
            {
                "name": "Secret",
                "privacy": "private",
                "start": at(4, 8),
                "stop": at(4, 9),
            }
        )
        with self.assertRaises(AccessError):
            self.mine.with_user(self.planner).event_id = secret
        with self.assertRaises(AccessError):
            self.env["pan.appointment.booking"].with_user(self.planner).create(
                {"type_id": self.kind.id, "partner_id": self.customer.id,
                 "start": at(5, 8), "event_id": secret.id}
            )  # fmt: skip

    def test_places_only_through_the_booking(self):
        with self.assertRaises(AccessError):
            self.env["pan.appointment.booking.line"].with_user(self.planner).create(
                {"booking_id": self.mine.id, "resource_id": self._resource().id}
            )

    def test_questions_of_own_types_only(self):
        Question = self.env["pan.appointment.question"].with_user(self.planner)
        own = Question.create({"name": "Mine"})
        own.name = "Ours"
        with self.assertRaises(AccessError):
            own.type_ids = self.kind
        with self.assertRaises(AccessError):
            Question.create({"name": "x", "type_ids": [Command.set(self.kind.ids)]})
        question = self.env["pan.appointment.question"].create({"name": "Q"})
        with self.assertRaises(AccessError):
            question.with_user(self.planner).name = "x"
        question.with_user(self.boss).name = "x"

    def test_user_shares_any_type(self):
        self.assertTrue(self.kind.with_user(self.planner).action_share()["res_id"])

    def test_employee_does_not_share(self):
        with self.assertRaises(AccessError):
            self.env["pan.appointment.invite"].with_user(self.ann).search([])

    def test_manager_publishes(self):
        self.kind.with_user(self.boss).action_toggle_published()
        self.assertTrue(self.kind.is_published)

    @mute_logger("odoo.addons.base.models.ir_model")
    def test_nobody_else(self):
        portal = self._user("portal", "base.group_portal")
        public = self.env.ref("base.public_user")
        for user in (portal, public):
            for model in (
                "booking",
                "type",
                "resource",
                "invite",
                "answer.input",
                "booking.line",
            ):
                with self.assertRaises(AccessError):
                    self.env[f"pan.appointment.{model}"].with_user(user).search([])

    def test_other_company(self):
        company = self.env["res.company"].create({"name": "Other"})
        stranger = self._user(
            "stranger", "pan_appointments.group_manager",
            company_id=company.id, company_ids=[Command.set(company.ids)],
        )  # fmt: skip
        self.kind.company_id = self.env.company
        env = self.env(user=stranger, context={"allowed_company_ids": company.ids})
        self.assertFalse(env["pan.appointment.booking"].search([]))
        self.assertNotIn(self.kind, env["pan.appointment.type"].search([]))
        self.assertFalse(env["pan.appointment.booking.line"].search([]))
        question = self.env["pan.appointment.question"].create(
            {"name": "Q", "type_ids": [Command.set(self.kind.ids)],
             "question_type": "select", "answer_ids": [Command.create({"name": "A"})]}
        )  # fmt: skip
        with self.assertRaises(AccessError):
            self.kind.slot_ids[0].with_env(env).unlink()
        with self.assertRaises(AccessError):
            question.with_env(env).name = "x"
        with self.assertRaises(AccessError):
            question.answer_ids.with_env(env).unlink()

    def test_sentinel_is_not_a_word(self):
        """A context over RPC cannot switch the checks off."""
        for value in (True, 1, "RAW", {}):
            with self.assertRaises(UserError):
                self.mine.with_user(self.planner).with_context(pan_raw=value).write(
                    {"user_id": self.bob.id}
                )

    def test_room_is_no_way_to_more_rights(self):
        """What is sent along with a room is written as who sends it."""
        manager = self._user("max", "pan_appointments.group_manager")
        system = self.env.ref("base.group_system")
        far = self._type(
            name="Far", company_id=self.env["res.company"].create({"name": "Far"}).id
        )
        # As in a request of the manager: Odoo writes users as who the transaction is of
        env = self.env["base"].with_user(manager).env
        self.patch(self.env.transaction, "default_env", env)
        with self.assertRaises(AccessError):
            env["pan.appointment.resource"].create(
                {"name": "Room", "type_ids": [Command.update(far.id, {"name": "Mine"})]}
            )
        with self.assertRaises(AccessError):
            self.env["pan.appointment.resource"].with_user(manager).create(
                {
                    "name": "Room",
                    "type_ids": [
                        Command.create(
                            {
                                "name": "Any",
                                "user_ids": [
                                    Command.update(
                                        manager.id,
                                        {"group_ids": [Command.link(system.id)]},
                                    )
                                ],
                            }
                        )
                    ],
                }
            )
        self.assertFalse(manager.has_group("base.group_system"))

    def test_template_of_something_else(self):
        """It is filled in as superuser, with the record of the same number."""
        template = self.env["mail.template"].create(
            {
                "name": "Contact",
                "model_id": self.env["ir.model"]._get_id("res.partner"),
                "subject": "{{ object.name }}",
            }
        )
        with self.assertRaises(ValidationError):
            self.kind.booked_template_id = template
            self.env.flush_all()

    def test_address_of_a_login_is_not_filled_in(self):
        """A new password goes there."""
        admin = self._user("sam", "base.group_system", email=False)
        user = self._user("rec", "pan_appointments.group_user")
        self.env["pan.appointment.booking"].with_user(user).create(
            {
                "type_id": self.kind.id,
                "partner_id": admin.partner_id.id,
                "email": "rec@example.com",
                "start": at(8, 8),
                "user_id": self.ann.id,
            }
        )
        self.assertFalse(admin.partner_id.email)

    def test_contact_of_another_company(self):
        user = self._user("rec", "pan_appointments.group_user")
        far = self.env["res.company"].create({"name": "Far"})
        self.other.company_id = far
        values = {"type_id": self.kind.id, "start": at(8, 8), "user_id": self.ann.id}
        Booking = self.env["pan.appointment.booking"].with_user(user)
        with self.assertRaises(AccessError):
            Booking.create({**values, "partner_id": self.other.id})
        booking = Booking.create({**values, "partner_id": self.customer.id})
        with self.assertRaises(AccessError):
            booking.partner_id = self.other
        with self.assertRaises(AccessError):
            booking.guest_ids = self.other

    def test_meeting_by_way_of_a_default(self):
        user = self._user("rec", "pan_appointments.group_user")
        meeting = self.env["calendar.event"].create(
            {"name": "Private", "start": at(5, 8), "stop": at(5, 9)}
        )
        booking = (
            self.env["pan.appointment.booking"]
            .with_user(user)
            .with_context(default_event_id=meeting.id)
            .create(
                {
                    "type_id": self.kind.id,
                    "partner_id": self.customer.id,
                    "start": at(8, 8),
                    "user_id": self.ann.id,
                }
            )
        )
        self.assertNotEqual(booking.sudo().event_id, meeting)
        self.assertEqual(meeting.name, "Private")
        self.assertEqual(meeting.start, at(5, 8))

    def test_calendar_is_no_way_around(self):
        """Everybody may change every meeting in Odoo, but not one with a customer that is not theirs."""
        clerk = self._user("clerk")
        event = self.yours.event_id.with_user(clerk)
        for context in ({}, {"pan_from_booking": True}, {"dont_notify": True}):
            meeting = event.with_context(**context)
            with self.assertRaises(AccessError):
                meeting.write({"start": at(5, 8), "stop": at(5, 9)})
            with self.assertRaises(AccessError):
                meeting.write({"active": False})
            with self.assertRaises(AccessError):
                meeting.unlink()
        self.assertEqual(self.yours.state, "booked")
        self.yours.event_id.with_user(self.bob).write(
            {"start": at(5, 8), "stop": at(5, 9)}
        )
        self.assertEqual(self.yours.start, at(5, 8))

    def test_nobody_passes_for_migrate(self):
        other = self._book(start=at(5, 8))
        event = self.mine.event_id.with_user(self.ann)
        with self.assertRaises(UserError):
            event.with_context(pan_appointment_import=True).write(
                {"start": other.start, "stop": other.stop}
            )
        before = self.env["mail.mail"].sudo().search_count([])
        self.mine.with_user(self.ann).with_context(
            pan_appointment_import=True
        )._check_handle()._cancel()
        self.assertGreater(self.env["mail.mail"].sudo().search_count([]), before)

    def test_contact_that_went_to_another_company(self):
        """Who was in it already does not stop the receptionist."""
        self.mine.partner_id.company_id = self.env["res.company"].create(
            {"name": "Far"}
        )
        booking = self.mine.with_user(self.planner)
        booking.start = at(5, 8)
        booking.phone = "0201234567"
        booking.guest_ids = self.other
        self.assertEqual(self.mine.start, at(5, 8))

    def test_customer_of_another_company(self):
        """Also for who sees both: the others here could not see them."""
        far = self.env["res.company"].create({"name": "Far"})
        self.planner.company_ids |= far
        self.other.company_id = far
        env = self.env(
            user=self.planner,
            context={"allowed_company_ids": [self.env.company.id, far.id]},
        )
        with self.assertRaises(UserError):
            self.mine.with_env(env).partner_id = self.other.with_env(env)

    def test_user_makes_a_customer(self):
        partner = self.env["res.partner"].with_user(self.planner).create({"name": "N"})
        self.assertTrue(partner)

    def test_manager_duplicates_a_table(self):
        table = self.env["pan.appointment.resource"].create(
            {"name": "Table", "capacity": 4}
        )
        copy = table.with_user(self.boss).copy()
        self.assertEqual((copy.name, copy.capacity), ("Table (copy)", 4))
        self.assertNotEqual(copy.resource_id, table.resource_id)

    def test_sync_is_only_odoos(self):
        """The context and the id in the other calendar can be sent by anybody."""
        clerk = self._user("clerk")
        event = self.mine.event_id.with_context(dont_notify=True)
        with patch.object(type(event), "_pan_is_linked", lambda event: True):
            with self.assertRaises(AccessError):
                event.with_user(clerk).write({"start": at(5, 8), "stop": at(5, 9)})
            with self.assertRaises(AccessError):
                event.with_user(clerk).unlink()
            event.with_user(self.ann).sudo().write(
                {"start": at(5, 8), "stop": at(5, 9)}
            )
        self.assertEqual(self.mine.start, at(5, 8))

    def test_follower_reads_no_more(self):
        """Following a type takes no rights, the message about a booking shows the customer."""
        clerk = self._user("clerk")
        people = clerk.partner_id | self.planner.partner_id
        self.kind.message_subscribe(people.ids)
        colleagues = self.mine._get_colleagues()
        self.assertIn(self.planner.partner_id, colleagues)
        self.assertNotIn(clerk.partner_id, colleagues)

    def test_not_moved_out_of_reach(self):
        """Odoo checks a record before a change, not what it became."""
        far = self.env["res.company"].create({"name": "Far"})
        own = (
            self.env["pan.appointment.type"]
            .with_user(self.planner)
            .create({"name": "Own", "category": "anytime"})
        )
        with self.assertRaises(UserError):
            self.mine.with_user(self.planner).company_id = far
        for vals in ({"company_id": far.id}, {"category": "recurring"}):
            with self.assertRaises(AccessError), self.cr.savepoint():
                own.write(vals)
        with self.assertRaises(AccessError), self.cr.savepoint():
            self.kind.with_user(self.boss).company_id = far
        slot = own.slot_ids[:1] or self.env["pan.appointment.slot"].with_user(
            self.planner
        ).create({"type_id": own.id})
        with self.assertRaises(AccessError), self.cr.savepoint():
            slot.type_id = self.kind
        Question = self.env["pan.appointment.question"]
        choice = [Command.create({"name": "A"})]
        values = {"name": "Q", "question_type": "select", "answer_ids": choice}
        theirs = Question.create({**values, "type_ids": [Command.set(self.kind.ids)]})
        question = Question.with_user(self.planner).create(values)
        with self.assertRaises(AccessError), self.cr.savepoint():
            question.answer_ids.question_id = theirs
        with self.assertRaises(AccessError):
            Question.with_user(self.planner).with_context(
                default_type_ids=[Command.set(self.kind.ids)]
            ).create({"name": "Card number?"})

    def test_page_shows_only_what_its_maker_sees(self):
        far = self.env["res.company"].create({"name": "Far"})
        self.other.company_id = far
        hidden = self._type(name="Hidden", company_id=far.id)
        Kind = self.env["pan.appointment.type"].with_user(self.planner)
        with self.assertRaises(AccessError), self.cr.savepoint():
            Kind.create(
                {"name": "x", "category": "anytime", "location_id": self.other.id}
            )
        own = Kind.create({"name": "Own", "category": "anytime"})
        with self.assertRaises(AccessError), self.cr.savepoint():
            own.location_id = self.other.id
        with self.assertRaises(AccessError):
            self.env["pan.appointment.invite"].with_user(self.planner).create(
                {"type_ids": [Command.set([own.id, hidden.id])]}
            )

    def test_branch_has_the_contacts_above_it(self):
        branch = self.env["res.company"].create(
            {"name": "Branch", "parent_id": self.env.company.id}
        )
        self.ann.company_ids |= branch
        self.other.company_id = self.env.company
        kind = self._type(name="There", company_id=branch.id)
        booking = self._book(kind, at(5, 8), partner_id=self.other.id)
        self.assertEqual(booking.partner_id, self.other)
