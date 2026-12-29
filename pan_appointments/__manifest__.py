# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Open Appointments",
    "summary": "Customers book a time online with a person, a room or a table, and move or cancel it themselves",
    "version": "19.0.1.2.0",
    "category": "Services/Appointment",
    "author": "Pantalytics B.V.",
    "website": "https://github.com/pantalytics/odoo-open-appointments",
    "description": """
<h3>Open source and community</h3>
<p>Open Appointments is open source (LGPL-3). Discuss, report issues and contribute on GitHub:</p>
<ul>
<li><a href="https://github.com/pantalytics/odoo-open-appointments" target="_blank">Repository</a></li>
<li><a href="https://github.com/pantalytics/odoo-open-appointments/issues" target="_blank">Issues</a></li>
<li><a href="https://github.com/pantalytics/odoo-open-appointments/discussions" target="_blank">Discussions</a></li>
<li><a href="https://github.com/pantalytics/odoo-open-appointments/pulls" target="_blank">Pull requests</a></li>
<li><a href="https://github.com/pantalytics/odoo-open-appointments/blob/main/CONTRIBUTING.md" target="_blank">CONTRIBUTING.md</a></li>
</ul>
""",
    "license": "LGPL-3",
    "depends": ["calendar", "portal", "resource"],
    "data": [
        "security/appointments_groups.xml",
        "security/ir.model.access.csv",
        "security/appointments_rules.xml",
        "security/report_rules.xml",
        "data/mail_templates.xml",
        "wizard/cancel_views.xml",
        "wizard/close_views.xml",
        "views/booking_views.xml",
        "views/question_views.xml",
        "views/resource_views.xml",
        "views/invite_views.xml",
        "views/type_views.xml",
        "views/calendar_views.xml",
        "views/menus.xml",
        "views/pages_pick.xml",
        "views/pages_booking.xml",
        "views/embed.xml",
        "views/portal.xml",
        "views/copies_views.xml",
        "views/report_views.xml",
        "wizard/share_views.xml",
    ],
    "demo": ["data/demo.xml"],
    "assets": {
        "web.assets_backend": ["pan_appointments/static/src/backend/calendar.js"],
        "web.assets_frontend": [
            "pan_appointments/static/src/js/pick.js",
            "pan_appointments/static/src/js/details.js",
            "pan_appointments/static/src/embed/frame.js",
            "pan_appointments/static/src/scss/appointments.scss",
        ],
    },
    "application": True,
    "uninstall_hook": "uninstall_hook",
    "installable": True,
}
