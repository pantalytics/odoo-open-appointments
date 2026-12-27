# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from werkzeug.urls import url_encode

from odoo.http import request

FRAME = "pan_appointments.frame_layout"
PAGE = "portal.frontend_layout"


def clean(value, length=200):
    text = value if isinstance(value, str) else ""
    return text.replace("\x00", "").strip()[:length]


class Pages:
    """How a page of ours is sent: who may put it in a frame, and what the links on it carry along.

    In a frame on another website a browser sends no cookies, or those of somebody who does not know that they are
    looking at us. So there everybody is a visitor, nothing is kept in a session, and there is no button that works for
    who is signed in. Only the websites of the link can show the frame."""

    def _open_frame(self, link):
        """Looked at in a frame: only through a link that has websites."""
        sites = request.params.get("embed") and link and link._get_embed_sources()
        request.pan_frame = sites or []
        if sites:
            self._as_visitor()

    def _again(self, record):
        """What was found before the frame opened still knows who is signed in, and would book in their name."""
        return record.with_env(request.env).sudo()

    def _is_framed(self):
        return bool(getattr(request, "pan_frame", None))

    def _as_visitor(self):
        website = getattr(request, "website", None)
        if website:
            user, company = website.sudo().user_id, website.sudo().company_id
        else:
            user = request.env.ref("base.public_user").sudo()
            company = user.company_id
        context = {**request.env.context, "allowed_company_ids": company.ids}
        request.session.can_save = False
        request.update_env(user=user.id, context=context)
        if website:
            request.website = website.with_env(request.env)

    def _carry(self, link=None, **more):
        """``?invite=...&embed=1``: what every link on our pages takes to the next one."""
        query = {"invite": link.token if link else "", **more}
        if self._is_framed():
            query["embed"] = 1
        query = {name: value for name, value in query.items() if value}
        return f"?{url_encode(query)}" if query else ""

    def _go(self, path, link=None, **more):
        """To another page of ours, in the language of this one: a frame has no cookie that remembers it."""
        url = path + self._carry(link, **more)
        if self._is_framed():
            url = request.env["ir.http"]._url_for(url)
        return request.redirect(url)

    def _render(self, template, values, link=None):
        framed = self._is_framed()
        response = request.render(
            template,
            {
                **values,
                "layout": FRAME if framed else PAGE,
                "framed": framed,
                "invite": link.token if link else "",
                "carry": self._carry(link),
            },
        )
        if link:
            # Whoever has the link may look, a search engine may not tell everybody
            response.headers["X-Robots-Tag"] = "noindex, nofollow"
        return self._guard(response)

    def _use_lang(self, lang):
        """A call from a page has the language of that page, which without a cookie nobody knows."""
        if lang and request.env["res.lang"].sudo()._get_data(code=clean(lang)):
            request.update_context(lang=clean(lang))

    def _guard(self, response):
        """Nobody puts a page with the buttons of a customer or a colleague under something else to click on."""
        sites = getattr(request, "pan_frame", None) or ["'self'"]
        response.headers["Content-Security-Policy"] = (
            f"frame-ancestors {' '.join(sites)}"
        )
        if sites == ["'self'"]:
            response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Cache-Control"] = "no-store"
        return response
