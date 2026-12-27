# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from ast import literal_eval

from odoo.exceptions import AccessError
from odoo.fields import Command
from odoo.tests import tagged

from .common import AppointmentCase, at


@tagged("post_install", "-at_install")
class TestReport(AppointmentCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.booking = cls._book(places=2, user_id=cls.ann.id)

    def _report(self, *groupby, user=None, types=None):
        self.env.flush_all()
        self.env.invalidate_all()
        Report = self.env["pan.appointment.report"].with_user(user or self.env.user)
        measures = ("count", "hours", "places", "no_show", "cancelled")
        return Report._read_group(
            [("type_id", "in", (types or self.kind).ids)],
            groupby,
            [f"{m}:sum" for m in measures] + ["days_ahead:avg"],
        )

    def test_numbers(self):
        self._book(start=at(2, 9))._cancel()
        no_show = self._book(start=at(2, 10))
        no_show.with_context(pan_appointment_import=True).state = "no_show"
        ((count, hours, places, gone, cancelled, ahead),) = self._report()
        self.assertEqual((count, hours, places), (3, 2, 3))
        self.assertEqual((gone, cancelled), (1, 1))
        # All made on Monday at 8:00 UTC, by the clock of the database
        self.assertIsNotNone(ahead)

    def test_days_ahead(self):
        for booking, made in (
            (self.booking, at(1, 8)),
            (self._book(None, at(2, 9)), at(9, 8)),
        ):
            self.env.flush_all()
            self.env.cr.execute(
                "UPDATE pan_appointment_booking SET create_date = %s WHERE id = %s",
                [made, booking.id],
            )
        # Put in afterwards: that says nothing about how far ahead people book
        self.assertEqual(self._report()[0][-1], 1)

    def test_day_on_the_clock_of_the_type(self):
        """23:30 on Tuesday in UTC is Wednesday in Brussels."""
        self.booking.with_context(pan_appointment_import=True).write(
            {"start": at(2, 23, 30), "stop": at(3, 0, 30)}
        )
        self.assertEqual([row[:2] for row in self._report("weekday")], [("3", 1)])

    def test_two_tables_count_once(self):
        tables = self._resource("T1", capacity=2) | self._resource("T2", capacity=2)
        kind = self._type(
            based_on="resources",
            user_ids=[],
            manage_capacity=True,
            resource_ids=[Command.set(tables.ids)],
        )
        self._book(kind, resource_ids=[Command.set(tables.ids)], places=4)
        rows = self._report("resource_ids", types=kind)
        self.assertEqual({row[0]: row[1] for row in rows}, dict.fromkeys(tables, 1))
        self.assertEqual(self._report(types=kind)[0][:3], (1, 1, 4))

    def test_person_and_month(self):
        self._book(start=at(5, 8, month=4), user_id=self.bob.id)
        self.assertEqual(
            {row[0]: row[1] for row in self._report("user_id")},
            {self.ann: 1, self.bob: 1},
        )
        self.assertEqual(len(self._report("start:month")), 2)

    def test_rights(self):
        self._book(start=at(2, 9), user_id=self.bob.id)
        planner = self._user("planner", "pan_appointments.group_user")
        self.assertEqual(self._report(user=self.ann)[0][0], 1)
        self.assertEqual(self._report(user=planner)[0][0], 2)
        company = self.env["res.company"].create({"name": "Other"})
        boss = self._user(
            "boss",
            "pan_appointments.group_manager",
            company_id=company.id,
            company_ids=[Command.set(company.ids)],
        )
        self.assertFalse(self._report(user=boss)[0][0])
        row = self.env["pan.appointment.report"].browse(self.booking.id)
        self.assertEqual(row.action_open_booking()["res_id"], self.booking.id)
        with self.assertRaises(AccessError):
            row.with_user(self.bob).action_open_booking()

    def test_answers(self):
        question, text = self.env["pan.appointment.question"].create(
            [
                {
                    "name": "Coffee?",
                    "question_type": "radio",
                    "answer_ids": [Command.create({"name": n}) for n in ("Yes", "No")],
                },
                {"name": "Why?"},
            ]
        )
        yes, no = question.answer_ids
        for start, user, answer in (
            (at(3, 8), self.ann, yes),
            (at(3, 9), self.ann, yes),
            (at(3, 8), self.bob, no),
        ):
            self._book(
                start=start,
                user_id=user.id,
                answer_ids=[
                    Command.create(
                        {"question_id": question.id, "value_answer_id": answer.id}
                    ),
                    Command.create({"question_id": text.id, "value_text": "So"}),
                ],
            )
        action = self.env.ref(
            "pan_appointments.answer_report_action"
        )._get_action_dict()
        domain = [*literal_eval(action["domain"]), ("type_id", "=", self.kind.id)]

        def counts(user):
            rows = (
                self.env["pan.appointment.answer.input"]
                .with_user(user)
                ._read_group(domain, ["question_id", "value_answer_id"], ["__count"])
            )
            return {row[1].id: row[2] for row in rows}

        planner = self._user("planner", "pan_appointments.group_user")
        self.assertEqual(counts(planner), {yes.id: 2, no.id: 1})
        self.assertEqual(counts(self.bob), {no.id: 1})
