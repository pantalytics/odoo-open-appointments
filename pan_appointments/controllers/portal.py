# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import http
from odoo.addons.portal.controllers.portal import CustomerPortal, pager
from odoo.http import request


class AppointmentPortal(CustomerPortal):
    """The appointments of a customer who has a login."""

    def _get_own_bookings_domain(self):
        return [("partner_id", "=", request.env.user.partner_id.id)]

    def _prepare_home_portal_values(self, counters):
        values = super()._prepare_home_portal_values(counters)
        if "appointment_count" in counters:
            values["appointment_count"] = (
                request.env["pan.appointment.booking"]
                .sudo()
                .search_count(self._get_own_bookings_domain())
            )
        return values

    @http.route(
        ["/my/appointments", "/my/appointments/page/<int:page>"],
        type="http",
        auth="user",
        website=True,
    )
    def my_appointments(self, page=1, **kwargs):
        Booking = request.env["pan.appointment.booking"].sudo()
        domain = self._get_own_bookings_domain()
        pages = pager(
            url="/my/appointments",
            total=Booking.search_count(domain),
            page=page,
            step=self._items_per_page,
        )
        bookings = Booking.search(
            domain, limit=self._items_per_page, offset=pages["offset"]
        )
        return request.render(
            "pan_appointments.my_appointments",
            {
                "bookings": bookings,
                "pager": pages,
                "page_name": "appointments",
                "default_url": "/my/appointments",
                "lang": request.env.lang,
            },
        )
