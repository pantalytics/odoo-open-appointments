# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import re
from datetime import timedelta

from odoo import fields, http
from odoo.fields import Command
from odoo.tests import HttpCase

from .common import BRUSSELS


class OnlineCase(HttpCase):
    """A visitor, and a type with one person."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["pan.appointment.type"].search([]).is_published = False
        cls.ann, cls.bob = (
            cls.env["res.users"].with_context(no_reset_password=True).create(
                [
                    {"name": n, "login": n, "email": f"{n}@example.com", "tz": BRUSSELS,
                     "group_ids": [Command.set(cls.env.ref("base.group_user").ids)]}
                    for n in ("ann-online", "bob-online")
                ]
            )
        )  # fmt: skip
        cls.kind = cls._type()
        # Not in the last hours before midnight, when the day differs per clock
        # From midnight: the first of a day, whatever time it is now, so that later ones exist
        soon = fields.Datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        cls.start = cls.kind._get_first_free(soon + timedelta(days=3))
        cls.text = cls.start.strftime("%Y-%m-%dT%H:%M")

    def setUp(self):
        super().setUp()
        self.authenticate(None, None)

    @classmethod
    def _type(cls, **vals):
        return cls.env["pan.appointment.type"].create(
            {
                "name": "Advice",
                "tz": BRUSSELS,
                "is_published": True,
                "interval": 1,
                "user_id": cls.ann.id,
                "user_ids": [Command.set(cls.ann.ids)],
                "question_ids": [],
                "slot_ids": [
                    Command.create({"weekday": str(d), "start_hour": 9, "end_hour": 17})
                    for d in range(1, 8)
                ],
                **vals,
            }
        )

    def _post(self, url, **data):
        if "csrf_token" not in data:
            data["csrf_token"] = http.Request.csrf_token(self)
        return self.url_open(url, data=data)

    def _book(self, kind=None, **data):
        kind = kind or self.kind
        page = self.url_open(
            f"/appointments/{kind.id}/details?start={self.text}&places={data.get('places', 1)}"
        )
        self.assertIn("o_pan_form", page.text)
        hidden = dict(
            re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)"', page.text)
        )
        return self.url_open(
            f"/appointments/{kind.id}/book",
            data={**hidden, "name": "Carla", "email": "Carla@Example.com", **data},
        )

    def _bookings(self, kind=None):
        return self.env["pan.appointment.booking"].search(
            [("type_id", "=", (kind or self.kind).id)]
        )

    def _times(self, kind=None, **params):
        kind = kind or self.kind
        return self.make_jsonrpc_request(f"/appointments/{kind.id}/times", params)

    def _free(self, result):
        return {
            t["start"] for week in result["weeks"] for day in week for t in day["times"]
        }
