# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import threading
import uuid
from datetime import timedelta

from odoo import SUPERUSER_ID, api, fields
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.modules.registry import DummyRLock, Registry
from odoo.service.model import retrying
from odoo.sql_db import db_connect
from odoo.tests import BaseCase, get_db_name, tagged
from odoo.tools import mute_logger


@tagged("post_install", "-at_install")
class TestConcurrent(BaseCase):
    """Customers at the same moment, each in a committed transaction of their own: in one it proves nothing."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.dbname = get_db_name()
        cls.registry = Registry(cls.dbname)
        # The tests run while the registry is locked by the thread that loads it; ours are other threads
        lock = Registry._lock
        Registry._lock = DummyRLock()
        cls.addClassCleanup(setattr, Registry, "_lock", lock)

    def setUp(self):
        super().setUp()
        self.addCleanup(self.clean)
        self.name = f"concurrent {uuid.uuid4()}"
        with self.transaction() as env:
            users = env["res.users"].with_context(no_reset_password=True).create(
                [{"name": f"{self.name} {n}", "login": f"{self.name} {n}",
                  "group_ids": [Command.set(env.ref("base.group_user").ids)]} for n in range(2)]
            )  # fmt: skip
            room = env["pan.appointment.resource"].create(
                {"name": self.name, "capacity": 4, "shareable": True}
            )
            slots = [
                Command.create({"weekday": str(d), "start_hour": 0, "end_hour": 24})
                for d in range(1, 8)
            ]
            common = {
                "tz": "UTC",
                "interval": 1,
                "question_ids": [],
                "slot_ids": slots,
                "user_id": users[0].id,
            }
            kinds = env["pan.appointment.type"].create(
                [
                    {**common, "name": f"{self.name} person", "user_ids": [Command.set(users[0].ids)]},
                    {**common, "name": f"{self.name} room", "based_on": "resources", "user_ids": [],
                     "manage_capacity": True, "resource_ids": [Command.set(room.ids)]},
                    {**common, "name": f"{self.name} two", "user_ids": [Command.set(users.ids)]},
                ]
            )  # fmt: skip
            self.person, self.room, self.two = kinds.ids
            self.partner_id = env["res.partner"].create({"name": self.name}).id
            self.start = kinds[0]._get_first_free(
                fields.Datetime.now() + timedelta(days=2)
            )

    def transaction(self):
        class Transaction:
            def __enter__(inner):
                inner.cr = db_connect(self.dbname).cursor()
                return api.Environment(inner.cr, SUPERUSER_ID, {})

            def __exit__(inner, kind, *_args):
                if kind is None:
                    inner.cr.commit()
                inner.cr.close()

        return Transaction()

    def clean(self):
        with self.transaction() as env:
            kinds = env["pan.appointment.type"].search([("name", "like", self.name)])
            bookings = env["pan.appointment.booking"].search(
                [("type_id", "in", kinds.ids)]
            )
            bookings.with_context(pan_appointment_import=True).write(
                {"state": "attended"}
            )
            bookings.unlink()
            kinds.unlink()
            env["pan.appointment.resource"].search([("name", "=", self.name)]).unlink()
            users = env["res.users"].search([("name", "like", self.name)])
            partners = users.partner_id | env["res.partner"].search(
                [("name", "like", self.name)]
            )
            users.unlink()
            partners.unlink()

    def together(self, *calls):
        """Every call in its own transaction, all of them having read the database before the first one writes."""
        barrier = threading.Barrier(len(calls))
        results = [None] * len(calls)

        def run(index, call):
            cr = db_connect(self.dbname).cursor()
            try:
                env = api.Environment(cr, SUPERUSER_ID, {})
                waited = []

                def attempt():
                    env["pan.appointment.booking"].search_count([])
                    if not waited:
                        waited.append(True)
                        barrier.wait(20)
                    return call(env)

                try:
                    results[index] = retrying(attempt, env)
                except UserError as error:
                    results[index] = error
            finally:
                cr.close()

        threads = [
            threading.Thread(target=run, args=(i, c)) for i, c in enumerate(calls)
        ]
        with mute_logger("odoo.sql_db", "odoo.service.model"):
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(60)
        return results

    def book(self, kind_id, places=1, start=None):
        def call(env):
            kind = env["pan.appointment.type"].browse(kind_id)
            return (
                env["pan.appointment.booking"]
                ._book_online(
                    kind,
                    start or self.start,
                    None,
                    places,
                    {"partner_id": self.partner_id},
                )
                .id
            )

        return call

    def test_one_person(self):
        results = self.together(*[self.book(self.person)] * 3)
        self.assertEqual(sum(isinstance(r, int) for r in results), 1, results)
        self.assertEqual(sum(isinstance(r, UserError) for r in results), 2, results)

    def test_two_people(self):
        """The one who waited gets the other person, not a refusal."""
        results = self.together(*[self.book(self.two)] * 2)
        self.assertTrue(all(isinstance(r, int) for r in results), results)
        with self.transaction() as env:
            self.assertEqual(
                len(env["pan.appointment.booking"].browse(results).user_id), 2
            )

    def test_two_types_of_one_person(self):
        results = self.together(
            self.book(self.person), self.book(self.two), self.book(self.two)
        )
        self.assertEqual(sum(isinstance(r, int) for r in results), 2, results)

    def test_shared_room(self):
        results = self.together(self.book(self.room, 3), self.book(self.room, 2))
        self.assertEqual(sum(isinstance(r, int) for r in results), 1, results)

    def test_moving_and_booking(self):
        with self.transaction() as env:
            moving = self.book(self.person, start=self.start + timedelta(hours=1))(env)

        def move(env):
            env["pan.appointment.booking"].browse(moving)._move_online(self.start, None)
            return moving

        results = self.together(move, self.book(self.person))
        self.assertEqual(sum(isinstance(r, int) for r in results), 1, results)

    def test_moving_and_cancelling(self):
        with self.transaction() as env:
            booking_id = self.book(self.person)(env)

        def move(env):
            env["pan.appointment.booking"].browse(booking_id).start = (
                self.start + timedelta(hours=2)
            )
            return 1

        def cancel(env):
            env["pan.appointment.booking"].browse(booking_id)._cancel()
            return 1

        self.assertEqual(self.together(move, cancel), [1, 1])
        with self.transaction() as env:
            booking = env["pan.appointment.booking"].browse(booking_id)
            self.assertEqual(booking.state, "cancelled")
            self.assertFalse(booking.event_id.active)
