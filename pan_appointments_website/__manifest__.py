# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Open Appointments on the Website",
    "summary": "A type of appointment per website, in the menu, in search engines and as a building block",
    "version": "19.0.1.0.0",
    "category": "Website/Website",
    "author": "Pantalytics B.V.",
    "website": "https://github.com/pantalytics/odoo-open-appointments",
    "license": "LGPL-3",
    "depends": ["pan_appointments", "website"],
    "data": [
        "data/menu.xml",
        "views/type_views.xml",
        "views/block.xml",
    ],
    "assets": {
        "web.assets_frontend": ["pan_appointments_website/static/src/block/block.js"],
        "website.assets_inside_builder_iframe": [
            "pan_appointments_website/static/src/block/block.edit.js",
        ],
        "website.website_builder_assets": [
            "pan_appointments_website/static/src/website_builder/*",
        ],
    },
    "auto_install": True,
    "uninstall_hook": "uninstall_hook",
    "installable": True,
}
