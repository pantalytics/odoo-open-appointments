# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.addons.pan_appointments.tests.online import OnlineCase


class WebsiteCase(OnlineCase):
    """Two websites of two companies. The one without a domain is what the tests look at."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Website = cls.env["website"]
        cls.here = cls.Website.get_current_website()
        cls.here.company_id = cls.env.company
        cls.there = cls.Website.create(
            {"name": "Elsewhere", "domain": "https://elsewhere.example.com"}
        )
        cls.kind.company_id = False
        cls.kind.name = "Everywhere"
        cls.mine = cls._type(name="Only Here", website_id=cls.here.id)
        cls.other = cls._type(name="Only There", website_id=cls.there.id)
        cls.hidden = cls._type(name="Hidden", is_published=False)
