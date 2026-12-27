# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Open Appointments: Timeline",
    "summary": "Appointments on a timeline of people and of rooms or tables, to make, move and plan around",
    "version": "19.0.1.0.0",
    "category": "Services/Appointment",
    "author": "Pantalytics B.V.",
    "website": "https://github.com/pantalytics/odoo-open-appointments",
    "license": "LGPL-3",
    "depends": ["pan_appointments", "pan_web_gantt"],
    "data": ["views/timeline_views.xml"],
    "assets": {
        # Where the view itself is: it loads with the first timeline somebody opens
        "web.assets_backend_lazy": ["pan_appointments_timeline/static/src/**/*"],
        "web.assets_unit_tests": ["pan_appointments_timeline/static/tests/**/*"],
    },
    "auto_install": True,
    "installable": True,
}
