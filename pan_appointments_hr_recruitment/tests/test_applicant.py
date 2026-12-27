# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.addons.pan_appointments.tests.common import AppointmentCase, at
from odoo.exceptions import AccessError
from odoo.tests import tagged

USER = "pan_appointments.group_user"


@tagged("post_install", "-at_install")
class TestApplicant(AppointmentCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.recruiter = cls._user(
            "recruiter", f"{USER},hr_recruitment.group_hr_recruitment_user"
        )
        cls.applicant = cls.env["hr.applicant"].create(
            {"partner_name": "Carla", "email_from": "carla@example.com"}
        )

    def _share(self, user):
        action = self.applicant.with_user(user).action_pan_share()
        Share = self.env["pan.appointment.share"].with_user(user)
        share = Share.with_context(**action["context"]).create(
            {"type_ids": self.kind.ids}
        )
        return self.env["pan.appointment.invite"].browse(share.action_share()["res_id"])

    def test_booking_belongs_to_the_applicant(self):
        invite = self._share(self.recruiter)
        self.assertEqual(invite.applicant_id, self.applicant)
        booking = self._online(invite_id=invite.id)
        self.assertEqual(self.applicant.meeting_ids, booking.event_id)
        self.assertIn("Booked", self.applicant.message_ids[0].body)
        booking._cancel()
        self.assertIn("Cancelled", self.applicant.message_ids[0].body)
        self.assertFalse(self._online().applicant_id)

    def test_no_opportunity(self):
        """With pan_appointments_crm next to it: an applicant is no customer, and hears of it once."""
        with_crm = "create_opportunity" in self.kind._fields
        if with_crm:
            self.kind.create_opportunity = True
        booking = self._online(invite_id=self._share(self.recruiter).id)
        if with_crm:
            self.assertFalse(booking.opportunity_id)
        told = self.applicant.message_ids.filtered(lambda m: "Booked" in (m.body or ""))
        self.assertEqual(len(told), 1)

    def test_rights(self):
        planner = self._user("planner", USER)
        invite = self._share(self.recruiter)
        self.assertNotEqual(
            self.kind.with_user(planner).action_share()["res_id"], invite.id
        )
        booking = self._online(invite_id=invite.id)
        booking.with_user(planner).write({"start": at(2, 9)})
        with self.assertRaises(AccessError):
            booking.with_user(planner).applicant_id
        with self.assertRaises(AccessError):
            invite.with_user(planner).applicant_id = self.applicant
        with self.assertRaises(AccessError):
            booking.with_user(self.recruiter).applicant_id = False
