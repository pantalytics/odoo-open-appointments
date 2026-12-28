# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Open Appointments CRM",
    "summary": "An opportunity for every appointment, the salesperson a customer knows, and times shared from an opportunity",
    "version": "19.0.1.0.0",
    "category": "Services/Appointment",
    "author": "Pantalytics B.V.",
    "website": "https://github.com/pantalytics/odoo-open-appointments",
    "license": "LGPL-3",
    "depends": ["pan_appointments", "crm"],
    "data": [
        "views/type_views.xml",
        "views/booking_views.xml",
        "views/lead_views.xml",
        "wizard/share_views.xml",
    ],
    "auto_install": True,
    "installable": True,
}
