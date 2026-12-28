# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Open Appointments: Payment",
    "summary": "Customers pay before their appointment is booked",
    "version": "19.0.1.0.0",
    "category": "Services/Appointment",
    "author": "Pantalytics B.V.",
    "website": "https://github.com/pantalytics/odoo-open-appointments",
    "license": "LGPL-3",
    "depends": ["pan_appointments", "account_payment"],
    "data": [
        "data/cron.xml",
        "data/mail_templates.xml",
        "views/type_views.xml",
        "views/booking_views.xml",
        "views/pages.xml",
    ],
    "auto_install": True,
    "uninstall_hook": "uninstall_hook",
    "installable": True,
}
