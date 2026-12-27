# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import re
from unittest.mock import patch

from odoo.exceptions import ConcurrencyError, UserError
from odoo.http import request
from odoo.tests import tagged

from ..controllers.booking import BookingController
from .online import OnlineCase


@tagged("post_install", "-at_install")
class TestCaptcha(OnlineCase):
    """What reCAPTCHA and Turnstile have in common in Odoo: a method that takes the token and raises. With Website there
    is the real one of reCAPTCHA as well, with an answer of ours instead of Google's."""

    def setUp(self):
        super().setUp()
        self.asked = []

    def _check(self, *answers):
        """The service, which gives these answers one after the other. A token counts once."""
        answers = list(answers)

        def verify(_http, action):
            self.asked.append((action, request.params.get("token")))
            if not answers.pop(0):
                raise UserError("Suspicious activity detected by the captcha.")

        IrHttp = self.env.registry["ir.http"]
        self.patch(IrHttp, "_verify_request_recaptcha_token", verify)

    def test_a_robot_is_refused_and_a_person_goes_on(self):
        self._check(False, True)
        page = self._book(guests="", phone="+32 2 555 12 12")
        self.assertEqual(page.status_code, 200)
        self.assertIn("The check against robots did not work.", page.text)
        self.assertIn("Carla@Example.com", page.text)
        self.assertIn("+32 2 555 12 12", page.text)
        self.assertFalse(self._bookings())
        self.assertFalse(
            self.env["res.partner"].search([("email", "=", "carla@example.com")])
        )
        self.assertIn("Booked", self._book().text)
        self.assertEqual([a for a, _t in self.asked], ["pan_appointment"] * 2)

    def test_not_asked_for_what_is_not_booked(self):
        self._check(True)
        self._book(name="")
        self.assertFalse(self.asked)
        data = {"key": "once-only"}
        self.assertIn("Booked", self._book(**data).text)
        # The same form again: it is theirs already, and the token is used
        page = self._post(
            f"/appointments/{self.kind.id}/book",
            name="Carla",
            email="carla@example.com",
            start=self.text,
            **data,
        )
        self.assertIn("Booked", page.text)
        self.assertEqual(len(self.asked), 1)
        self.assertEqual(len(self._bookings()), 1)

    def test_somebody_else_books_at_the_same_moment(self):
        """Odoo then runs the request again. The token of the captcha is used by then."""
        self._check(True, False)
        limits, runs = BookingController._check_limits, []

        def busy(controller, *args):
            runs.append(1)
            if len(runs) == 1:
                raise ConcurrencyError("busy")
            return limits(controller, *args)

        with (
            patch.object(BookingController, "_check_limits", busy),
            patch("odoo.service.model.time.sleep"),
        ):
            page = self._book()
        self.assertEqual(len(runs), 2)
        self.assertIn("Booked", page.text)
        self.assertEqual(len(self.asked), 1)

    def test_google(self):
        """The code of Odoo itself, and Google stubbed: what is sent there and what comes back."""
        if "enable_recaptcha" not in self.env["res.config.settings"]._fields:
            self.assertNotIn("google_recaptcha", self.env.registry._init_modules)
            return
        config = self.env["ir.config_parameter"].sudo()
        config.set_param("enable_recaptcha", True)
        config.set_param("recaptcha_private_key", "secret")
        config.set_param("recaptcha_min_score", "0.7")
        sent = []
        answer = {"success": True, "score": 0.9, "action": "pan_appointment"}

        class Response:
            def json(self):
                return dict(answer)

        def post(url, data=None, **kwargs):
            sent.append((url, data["response"]))
            return Response()

        path = "odoo.addons.google_recaptcha.models.ir_http.requests.post"
        with patch(path, post):
            for wrong in (
                {"score": 0.1},
                {"success": False, "error-codes": ["timeout-or-duplicate"]},
                {"success": False, "error-codes": ["invalid-input-response"]},
            ):
                good = dict(answer)
                answer.update(wrong)
                page = self._book(recaptcha_token_response="a-token")
                self.assertIn("The check against robots did not work.", page.text)
                self.assertFalse(self._bookings())
                answer.clear()
                answer.update(good)
            page = self._book(recaptcha_token_response="a-token")
        self.assertIn("Booked", page.text)
        self.assertEqual(len(sent), 4)
        self.assertTrue(re.search(r"recaptcha\.net/", sent[0][0]))
        self.assertEqual(sent[0][1], "a-token")
