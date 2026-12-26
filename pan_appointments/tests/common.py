# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import datetime

from freezegun import freeze_time

from odoo.fields import Command
from odoo.tests import TransactionCase

BRUSSELS = "Europe/Brussels"
# A Monday. In Brussels it is an hour later, and two hours later after the clock changes on March 28.
NOW = datetime(2027, 3, 1, 8, 0)


def at(day, hour, minute=0, month=3):
    return datetime(2027, month, day, hour, minute)


class AppointmentCase(TransactionCase):
    """Monday March 1 2027, 8:00 UTC. A person without working hours, so that opening hours are all that counts."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        frozen = freeze_time(NOW)
        frozen.start()
        cls.addClassCleanup(frozen.stop)
        cls.env = cls.env(context={**cls.env.context, "tz": BRUSSELS, "lang": "en_US"})
        cls.env.company.partner_id.write(
            {"tz": BRUSSELS, "email": "office@example.com"}
        )
        cls.ann = cls._user("ann")
        cls.bob = cls._user("bob")
        cls.customer = cls.env["res.partner"].create(
            {"name": "Carla Customer", "email": "carla@example.com", "tz": BRUSSELS}
        )
        cls.other = cls.env["res.partner"].create(
            {"name": "Olaf Other", "email": "olaf@example.com", "tz": BRUSSELS}
        )
        cls.kind = cls._type()

    @classmethod
    def _user(cls, login, groups="base.group_user", **vals):
        return (
            cls.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": login.capitalize(),
                    "login": f"{login}@example.com",
                    "email": f"{login}@example.com",
                    "tz": BRUSSELS,
                    "notification_type": "email",
                    "group_ids": [
                        Command.set([cls.env.ref(g).id for g in groups.split(",")])
                    ],
                    **vals,
                }
            )
        )

    @classmethod
    def _type(cls, **vals):
        """Every day from 9 to 12, an hour each, starting on the hour."""
        return cls.env["pan.appointment.type"].create(
            {
                "name": "Advice",
                "tz": BRUSSELS,
                "duration": 1,
                "interval": 1,
                "min_schedule_hours": 0,
                "user_id": cls.ann.id,
                "user_ids": [Command.set(cls.ann.ids)],
                "question_ids": [],
                "reminder_ids": [],
                "slot_ids": [
                    Command.create(
                        {"weekday": str(day), "start_hour": 9, "end_hour": 12}
                    )
                    for day in range(1, 8)
                ],
                **vals,
            }
        )

    @classmethod
    def _resource(cls, name="Room", **vals):
        return cls.env["pan.appointment.resource"].create({"name": name, **vals})

    @classmethod
    def _book(cls, kind=None, start=None, **vals):
        return cls.env["pan.appointment.booking"].create(
            {
                "type_id": (kind or cls.kind).id,
                "start": start or at(2, 8),
                "partner_id": cls.customer.id,
                **vals,
            }
        )

    def _online(self, kind=None, start=None, who=None, places=1, **vals):
        kind = (kind or self.kind).sudo().with_context(pan_online=True)
        return kind.env["pan.appointment.booking"]._book_online(
            kind,
            start or at(2, 8),
            who,
            places,
            {
                "partner_id": self.customer.id,
                "contact_name": "Carla",
                "email": "carla@example.com",
                **vals,
            },
        )

    def _starts(self, kind=None, first=None, last=None, **kwargs):
        """The free times as the wall in Brussels shows them, '02 09:00'."""
        from ..tools import to_local

        free = (kind or self.kind)._get_free(
            first or at(2, 0), last or at(3, 0), **kwargs
        )
        return [to_local(f[0], BRUSSELS).strftime("%d %H:%M") for f in free]


class MailCase(AppointmentCase):
    """What was mailed since ``_mark``."""

    def _mails(self, partner=None):
        mails = (
            self.env["mail.mail"].sudo().search([("id", ">", self.last)], order="id")
        )
        if partner:
            mails = mails.filtered(lambda m: partner in m.recipient_ids)
        return mails

    def _subject(self, partner):
        """With ordinary spaces: Odoo and Babel do not agree about the one before AM."""
        return self._mails(partner).subject.replace("\u202f", " ")

    def setUp(self):
        super().setUp()
        self._mark()

    def _mark(self):
        self.env.flush_all()
        self.last = (
            self.env["mail.mail"].sudo().search([], limit=1, order="id desc").id or 0
        )
