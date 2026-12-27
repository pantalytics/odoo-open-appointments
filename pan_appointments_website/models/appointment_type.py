# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models
from odoo.exceptions import ValidationError
from odoo.tools import html2plaintext

EDITOR = "website.group_website_restricted_editor"


class AppointmentType(models.Model):
    _name = "pan.appointment.type"
    _inherit = [
        "pan.appointment.type",
        "website.published.multi.mixin",
        "website.seo.metadata",
    ]

    def _compute_website_url(self):
        super()._compute_website_url()
        for kind in self.filtered("id"):
            kind.website_url = f"/appointments/{kind.id}"

    @api.depends("website_id.domain")
    def _compute_url(self):
        super()._compute_url()

    @api.depends("is_published")
    @api.depends_context("uid", "su")
    def _compute_can_publish(self):
        """Who does it in Appointments does it here. Somebody else can take their own type off the page."""
        manager = self.env.su or self.env.user.has_group(
            "pan_appointments.group_manager"
        )
        for kind in self:
            may = manager or kind.is_published
            kind.can_publish = bool(may and kind.has_access("write"))

    @api.constrains("website_id", "company_id")
    def _check_website_company(self):
        if self.env.context.get("pan_appointment_import"):
            return
        for kind in self.sudo():
            company = kind.website_id.company_id
            if company and kind.company_id and kind.company_id != company:
                raise ValidationError(
                    self.env._(
                        '"%s" is a website of another company.', kind.website_id.name
                    )
                )

    def write(self, vals):
        if "is_published" in vals and not (
            vals["is_published"] or any(self.mapped("is_published"))
        ):
            # Nothing changes, so there is nothing that Website has to refuse
            vals = {k: v for k, v in vals.items() if k != "is_published"}
        return super().write(vals)

    def _get_page_domain(self):
        """Those of this website and its company. Not the company of who is signed in: the page is the same for all."""
        website = self.env["website"].get_current_website()
        return [
            ("is_published", "=", True),
            ("company_id", "in", [False, website.sudo().company_id.id]),
            ("website_id", "in", [False, website.id]),
        ]

    def _is_on_page(self):
        """What is not in the list is not there by its address either. A link opens it on every website."""
        here = self.sudo().filtered_domain(self._get_page_domain())
        return super()._is_on_page() and bool(here)

    def _default_website_meta(self):
        """What a search engine or a chat shows of the page, until somebody writes something better."""
        meta = super()._default_website_meta()
        text = " ".join(html2plaintext(self.message_intro or "").split())
        if len(text) > 160:
            text = text[:160].rsplit(" ", 1)[0] + "..."
        if text:
            meta["default_meta_description"] = text
            meta["default_opengraph"]["og:description"] = text
            meta["default_twitter"]["twitter:description"] = text
        if self.image_512 and self._is_on_page():
            image = f"/appointments/{self.id}/image/type/{self.id}"
            meta["default_opengraph"]["og:image"] = image
            meta["default_twitter"]["twitter:image"] = image
        return meta

    def action_preview(self):
        """In the website app, with the switch to publish it, for who can use that."""
        if self.env.user.has_group(EDITOR):
            return self.open_website_url()
        action = super().action_preview()
        action["url"] = self.url
        return action
