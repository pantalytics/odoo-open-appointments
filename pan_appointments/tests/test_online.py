# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import re
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

from odoo import fields, http
from odoo.fields import Command
from odoo.tests import HttpCase, tagged
from odoo.tools import mute_logger

from .common import BRUSSELS


@tagged("post_install", "-at_install")
class TestOnline(HttpCase):
    """What a visitor can do with a browser, and with whatever else sends requests."""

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

    def test_pages(self):
        page = self.url_open("/appointments")
        self.assertIn(f"/appointments/{self.kind.id}", page.text)
        page = self.url_open(f"/appointments/{self.kind.id}")
        self.assertEqual(page.status_code, 200)
        self.assertIn("o_pan_pick", page.text)

    def test_book(self):
        response = self._book()
        booking = self._bookings()
        self.assertEqual(len(booking), 1)
        self.assertIn(booking.token, response.url)
        self.assertIn("Booked", response.text)
        self.assertEqual(
            (booking.email, booking.contact_name), ("carla@example.com", "Carla")
        )
        self.assertEqual(
            (booking.start, booking.user_id, booking.state),
            (self.start, self.ann, "booked"),
        )
        result = self._times(month=self.start.strftime("%Y-%m"), tz=BRUSSELS)
        self.assertNotIn(self.text, self._free(result))

    def test_twice_the_same_form(self):
        self._book(key="a" * 32)
        second = self._post(
            f"/appointments/{self.kind.id}/book",
            start=self.text,
            name="Carla",
            email="carla@example.com",
            key="a" * 32,
        )
        self.assertEqual(len(self._bookings()), 1)
        self.assertIn(self._bookings().token, second.url)

    def test_taken_in_the_meantime(self):
        self._book()
        response = self._post(
            f"/appointments/{self.kind.id}/book",
            start=self.text, name="Olaf", email="olaf@example.com", phone="0123456789", key="b" * 32,
        )  # fmt: skip
        self.assertEqual(len(self._bookings()), 1)
        self.assertIn("not free any more", response.text)
        self.assertIn('value="olaf@example.com"', response.text)
        self.assertIn('<select id="start"', response.text)

    def test_wrong_input_is_kept(self):
        response = self._book(name="", email="nobody", phone="abc")
        self.assertFalse(self._bookings())
        for text in (
            "Fill in your name.",
            "Fill in a valid email address.",
            "Fill in a valid phone number.",
            'value="nobody"',
        ):
            self.assertIn(text, response.text)

    def test_half_an_address(self):
        page = self._book(email="jan@example")
        self.assertIn("Fill in a valid email address.", page.text)
        self.assertFalse(self._bookings())
        # Where the mail went, to see a mistake
        self.assertIn("jan@example.com", self._book(email="jan@example.com").text)

    def test_script_in_a_name(self):
        response = self._book(name="<script>alert(1)</script>", email="x")
        self.assertNotIn("<script>alert(1)", response.text)

    def test_robot(self):
        self._book(website="http://spam.example.com")
        self.assertFalse(self._bookings())

    def test_only_offered_times(self):
        odd = (self.start + timedelta(minutes=7)).strftime("%Y-%m-%dT%H:%M")
        far = (self.start + timedelta(days=400)).strftime("%Y-%m-%dT%H:%M")
        for start in (
            odd,
            far,
            "2020-01-01T09:00",
            "x",
            "",
            "9999-12-31T23:59",
            "0001-01-01T00:00",
        ):
            self._post(
                f"/appointments/{self.kind.id}/book",
                start=start,
                name="A",
                email="a@example.com",
                key=f"k{start}",
            )
        self.assertFalse(self._bookings())

    @mute_logger("odoo.http")
    def test_strange_input(self):
        base = f"/appointments/{self.kind.id}"
        for url in (
            f"{base}?places=x&who=y&tz=z&invite=%00", f"{base}?places=-5&who=99999999999999999999",
            f"{base}/details?start={self.text}&places=1000&who=-1&tz=../etc", f"{base}/details", f"{base}/details?start=%00",
        ):  # fmt: skip
            self.assertEqual(self.url_open(url).status_code, 200, url)
        for params in (
            {"month": "x"}, {"month": "0000-00"}, {"month": "9999-12"}, {"month": 5}, {"places": "x", "who": {}},
            {"tz": []}, {"month": "1971-01"}, {"invite": {"a": 1}},
        ):  # fmt: skip
            self.assertTrue(self._times(**params)["weeks"], params)

    @mute_logger("odoo.http")
    def test_not_published(self):
        self.kind.is_published = False
        base = f"/appointments/{self.kind.id}"
        for url in (
            base,
            f"{base}/details?start={self.text}",
            f"{base}?invite=x",
            "/appointments/99999999",
        ):
            self.assertEqual(self.url_open(url).status_code, 404, url)
        self.assertEqual(
            self._post(f"{base}/book", start=self.text, key="x").status_code, 404
        )
        self.assertNotIn(base, self.url_open("/appointments").text)

    def _link(self, kinds, **vals):
        return self.env["pan.appointment.invite"].create(
            {"type_ids": [Command.set(kinds.ids)], **vals}
        )

    def test_link(self):
        self.kind.is_published = False
        link = self._link(self.kind)
        page = self.url_open(f"/book/{link.short_code}")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(parse_qs(urlparse(page.url).query)["invite"], [link.token])
        two = self._link(self.kind | self._type(name="Second", is_published=False))
        page = self.url_open(f"/book/{two.short_code}")
        self.assertIn("Second", page.text)
        link.active = False
        with mute_logger("odoo.http"):
            self.assertEqual(self.url_open(f"/book/{link.short_code}").status_code, 404)
            self.assertEqual(
                self.url_open(
                    f"/appointments/{self.kind.id}?invite={link.token}"
                ).status_code,
                404,
            )

    def test_link_with_one_person(self):
        self.kind.write(
            {"user_ids": [Command.link(self.bob.id)], "assign": "who_first"}
        )
        link = self._link(
            self.kind, choice="some", user_ids=[Command.set(self.bob.ids)]
        )
        page = self.url_open(f"/appointments/{self.kind.id}?invite={link.token}")
        self.assertNotIn("ann-online", page.text)
        self._book(invite=link.token, who=self.ann.id)
        self.assertNotEqual(self._bookings().user_id, self.ann)

    def test_questions(self):
        Question = self.env["pan.appointment.question"]
        text = Question.create({"name": "Why?", "question_required": True})
        many = Question.create(
            {
                "name": "Which?",
                "question_type": "checkbox",
                "answer_ids": [Command.create({"name": n}) for n in "abc"],
            }
        )
        strange = Question.create(
            {
                "name": "z",
                "question_type": "radio",
                "answer_ids": [Command.create({"name": "z"})],
            }
        )
        self.kind.question_ids = text | many
        self.assertIn("Answer this question.", self._book().text)
        ids = many.answer_ids.ids
        response = self._book(
            **{
                f"question_{text.id}": "Because",
                f"question_{many.id}": [ids[0], ids[2], strange.answer_ids.id],
            }
        )
        self.assertIn("Because", response.text)
        self.assertEqual(
            self._bookings().answer_ids.mapped("value"), ["Because", "a", "c"]
        )

    def test_guests(self):
        self.kind.allow_guests = True
        self.assertIn(
            "Fill in valid email addresses.", self._book(guests="nobody").text
        )
        self._book(guests="gus@example.com, carla@example.com;gus@example.com")
        self.assertEqual(
            self._bookings().guest_ids.mapped("email"), ["gus@example.com"]
        )

    def test_contact_of_another_company(self):
        """A type of one company, seen with another as the current one."""
        far = self.env["res.company"].create({"name": "Far"})
        there = self.env["res.partner"].create(
            {"name": "There", "email": "carla@example.com", "company_id": far.id}
        )
        self._book()
        self.assertNotEqual(self._bookings().partner_id, there)

    def test_type_without_a_company(self):
        """The booking gets the company of the person: a contact of the website's is not of that one."""
        far = self.env["res.company"].create({"name": "Far"})
        self.ann.write({"company_ids": [(4, far.id)], "company_id": far.id})
        self.kind.company_id = False
        there = self.env["res.partner"].create(
            {
                "name": "Real Name",
                "email": "carla@example.com",
                "company_id": self.env.company.id,
            }
        )
        page = self._book()
        self.assertNotIn("Real Name", page.text)
        self.assertEqual(self._bookings().company_id, far)
        self.assertNotEqual(self._bookings().partner_id, there)

    def test_known_contact_is_not_changed_nor_shown(self):
        partner = self.env["res.partner"].create(
            {"name": "Real Name", "email": "carla@example.com", "phone": "111"}
        )
        response = self._book(phone="0123456789")
        self.assertEqual(self._bookings().partner_id, partner)
        self.assertEqual((partner.name, partner.phone), ("Real Name", "111"))
        self.assertNotIn("Real Name", response.text)

    def test_limit_per_customer(self):
        self.kind.customer_limit = 1
        self._book()
        self.start += timedelta(days=1)
        self.text = self.start.strftime("%Y-%m-%dT%H:%M")
        self.assertIn("You have appointments already.", self._book().text)
        self.assertEqual(len(self._bookings()), 1)

    def test_back_after_booking(self):
        """Their own appointment is in the way: that is no reason to say it is taken."""
        self._book()
        page = self.url_open(f"/appointments/{self.kind.id}/details?start={self.text}")
        self.assertIn(self._bookings().token, page.url)

    def test_no_contact_without_a_booking(self):
        self._book()
        count = self.env["res.partner"].search_count([])
        self._post(
            f"/appointments/{self.kind.id}/book",
            start=self.text, key="b" * 32, name="Olaf", email="olaf@example.com",
        )  # fmt: skip
        self.assertEqual(len(self._bookings()), 1)
        self.assertEqual(self.env["res.partner"].search_count([]), count)

    def test_not_for_advertising(self):
        self.assertIn(
            "Fill in your name.", self._book(name="Win http://x.example").text
        )
        self.kind.allow_guests = True
        guest = self.env["res.partner"].create(
            {"name": "Gia", "email": "gia@example.com"}
        )
        self.env["pan.appointment.booking"].create(
            [
                {
                    "type_id": self.kind.id,
                    "partner_id": self.ann.partner_id.id,
                    "guest_ids": [Command.link(guest.id)],
                    "start": self.start + timedelta(days=1, hours=hour),
                }
                for hour in range(10)
            ]
        )
        page = self._book(guests="gia@example.com")
        self.assertIn("too many bookings", page.text)
        self.assertEqual(len(self._bookings()), 10)

    def test_moved_too_often(self):
        self._book()
        booking = self._bookings()
        booking.move_count = 10
        later = (self.start + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
        page = self._post(f"/appointments/booking/{booking.token}/moved", start=later)
        self.assertIn("can no longer be changed here", page.text)
        self.assertEqual(booking.start, self.start)

    def test_move(self):
        self._book()
        booking = self._bookings()
        base = f"/appointments/booking/{booking.token}"
        self.assertIn("o_pan_move", self.url_open(f"{base}/move").text)
        free = self._free(
            self._times(
                token=booking.token, month=self.start.strftime("%Y-%m"), tz=BRUSSELS
            )
        )
        self.assertIn(self.text, free)
        later = self.start + timedelta(hours=1)
        self._post(
            f"{base}/moved", start=later.strftime("%Y-%m-%dT%H:%M"), who=self.ann.id
        )
        self.assertEqual(booking.start, later)
        page = self._post(
            f"{base}/moved",
            start=(later + timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M"),
        )
        self.assertIn("no longer free", page.text)
        self.assertEqual(booking.start, later)

    @mute_logger("odoo.http")
    def test_cancel(self):
        self._book()
        booking = self._bookings()
        base = f"/appointments/booking/{booking.token}"
        # A mail program that opens every link cancels nothing
        self.assertEqual(self.url_open(f"{base}/cancel").status_code, 405)
        self.assertEqual(
            self.url_open(f"{base}/cancel", data={"reason": "x"}).status_code, 400
        )
        self.assertEqual(booking.state, "booked")
        self.assertIn("Cancelled", self._post(f"{base}/cancel", reason="Ill").text)
        self.assertEqual((booking.state, booking.cancel_reason), ("cancelled", "Ill"))
        self._post(f"{base}/moved", start=self.text)
        self.assertEqual(booking.state, "cancelled")

    def test_too_late(self):
        self._book()
        booking = self._bookings()
        self.kind.min_cancellation_hours = 1000
        page = self._post(f"/appointments/booking/{booking.token}/cancel")
        self.assertIn("can no longer be changed", page.text)
        self.assertEqual(booking.state, "booked")

    @mute_logger("odoo.http")
    def test_token(self):
        self._book()
        for token in ("x", "False", "0"):
            self.assertEqual(
                self.url_open(f"/appointments/booking/{token}").status_code, 404, token
            )

    def test_ics(self):
        self._book()
        response = self.url_open(
            f"/appointments/booking/{self._bookings().token}/appointment.ics"
        )
        self.assertIn("BEGIN:VCALENDAR", response.text)

    def test_portal(self):
        partner = self.env["res.partner"].create(
            {"name": "Pia", "email": "pia@example.com"}
        )
        self.env["res.users"].with_context(no_reset_password=True).create(
            {"name": "Pia", "login": "pia", "password": "piapiapia", "partner_id": partner.id,
             "group_ids": [Command.set(self.env.ref("base.group_portal").ids)]}
        )  # fmt: skip
        self._book()
        self.authenticate("pia", "piapiapia")
        self.assertIn(
            "You have no appointments.", self.url_open("/my/appointments").text
        )
        self.start += timedelta(days=1)
        self.text = self.start.strftime("%Y-%m-%dT%H:%M")
        self._book(email="pia@example.com")
        mine = self._bookings().filtered(lambda b: b.partner_id == partner)
        page = self.url_open("/my/appointments").text
        self.assertIn(mine.token, page)
        self.assertNotIn((self._bookings() - mine).token, page)
        self.assertEqual(self.url_open("/my").status_code, 200)

    @mute_logger("odoo.http")
    def test_pictures(self):
        base = f"/appointments/{self.kind.id}/image"
        self.assertEqual(self.url_open(f"{base}/users/{self.ann.id}").status_code, 404)
        self.kind.show_avatars = True
        self.assertEqual(self.url_open(f"{base}/users/{self.ann.id}").status_code, 200)
        self.assertEqual(self.url_open(f"{base}/users/{self.bob.id}").status_code, 404)
        self.assertEqual(self.url_open(f"{base}/res.partner/1").status_code, 404)
