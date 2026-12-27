# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import http
from odoo.addons.pan_appointments.controllers.common import to_int
from odoo.addons.pan_appointments.controllers.main import AppointmentController
from odoo.http import request
from odoo.tools.translate import LazyTranslate

_lt = LazyTranslate(__name__)

LAYOUTS = ("cards", "list")
MAX_TYPES = 50


def sitemap_types(env, rule, qs):
    """The page of every type that is published here."""
    Kind = env["pan.appointment.type"].sudo()
    for kind in Kind.search(Kind._get_page_domain()):
        if not qs or qs.lower() in kind.website_url:
            yield {"loc": kind.website_url}


class WebsiteAppointments(AppointmentController):
    @http.route(list_as_website_content=_lt("Appointments"))
    def types(self, **kwargs):
        return super().types(**kwargs)

    @http.route(sitemap=sitemap_types)
    def pick(self, *args, **kwargs):
        return super().pick(*args, **kwargs)

    def _render(self, template, values, link=None):
        """The switch to publish and what search engines show belong to the page of a type."""
        own = template == "pan_appointments.pick_page" and not values.get("booking")
        if own and not link and not self._is_framed():
            values = {**values, "main_object": values["kind"].sudo(False)}
        return super()._render(template, values, link)

    @http.route(
        "/appointments/block",
        type="jsonrpc",
        auth="public",
        website=True,
        readonly=True,
    )
    def block(self, type_ids=None, layout=None, lang=None, **kwargs):
        """What the building block shows: only what is on the page with all appointments of this website as well. The
        numbers in the block are of when somebody made it, and anybody can send others."""
        self._use_lang(lang)
        Kind = request.env["pan.appointment.type"].sudo()
        domain = Kind._get_page_domain()
        wanted = type_ids if isinstance(type_ids, list) else []
        wanted = [to_int(i) for i in wanted[:MAX_TYPES]]
        if wanted:
            domain.append(("id", "in", wanted))
        kinds = Kind.search(domain, limit=MAX_TYPES)
        kinds = kinds.filtered(lambda k: not self._is_abroad(k))
        if wanted:
            kinds = kinds.sorted(lambda k: wanted.index(k.id))
        if not kinds:
            return ""
        return request.env["ir.qweb"]._render(
            "pan_appointments_website.block_content",
            {
                "kinds": kinds,
                "layout": layout if layout in LAYOUTS else LAYOUTS[0],
                "single": len(wanted) == 1,
                "carry": "",
            },
        )
