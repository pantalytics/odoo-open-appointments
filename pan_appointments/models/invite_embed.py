# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import re
from urllib.parse import urlsplit

from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import ValidationError

LABEL = r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
HOST = re.compile(rf"(\*\.{LABEL}\.)?{LABEL}(\.{LABEL})*")
MAX_SITES = 20

# The page around it only hears how high the frame is, and listens to nobody but the frame
SNIPPET = Markup("""\
<iframe id="{id}" src="{src}" title="{title}" style="width:100%;height:760px;border:0"></iframe>
<script>
(function () {{
  var frame = document.getElementById("{id}"), pages = 0;
  window.addEventListener("message", function (event) {{
    if (event.source !== frame.contentWindow || event.origin !== "{origin}") return;
    var height = Number(event.data && event.data.pan_appointments_height);
    if (height > 0) frame.style.height = Math.min(Math.ceil(height), 20000) + "px";
  }});
  frame.addEventListener("load", function () {{
    if (pages++ && frame.getBoundingClientRect().top < 0) frame.scrollIntoView();
  }});
}})();
</script>""")


class AppointmentInvite(models.Model):
    _inherit = "pan.appointment.invite"

    embed_sites = fields.Char(
        "Websites",
        help="Only these websites can show it, e.g. www.example.com. Empty: none.",
    )
    embed_html = fields.Text("HTML", compute="_compute_embed_html")

    @api.model
    def _read_site(self, word):
        """What a browser compares: ``https://www.example.com``. Nothing when it is not a website."""
        try:
            parts = urlsplit(word if "://" in word else f"https://{word}")
            host, port = parts.hostname or "", parts.port
            if not host.isascii():
                star = "*." if host.startswith("*.") else ""
                host = star + host.removeprefix("*.").encode("idna").decode()
        except (ValueError, UnicodeError):
            return ""
        if (
            parts.scheme not in ("http", "https")
            or parts.username
            or not HOST.fullmatch(host)
            or not ("." in host or host == "localhost")
            or len(host) > 253
        ):
            return ""
        return f"{parts.scheme}://{host}{f':{port}' if port else ''}"

    def _get_embed_sources(self):
        """The websites as the browser wants them. With and without www: hardly anybody knows which of the two it is."""
        self.ensure_one()
        sources = []
        for word in re.split(r"[\s,;]+", self.embed_sites or ""):
            site = word and self._read_site(word)
            if not site:
                continue
            scheme, host = site.split("://")
            other = host.removeprefix("www.")
            if other == host and "." in host and not host.startswith("*."):
                other = f"www.{host}"
            sources += [site, f"{scheme}://{other}"]
        return list(dict.fromkeys(sources))

    @api.constrains("embed_sites")
    def _check_embed_sites(self):
        for invite in self:
            words = [w for w in re.split(r"[\s,;]+", invite.embed_sites or "") if w]
            wrong = [word for word in words if not self._read_site(word)]
            if wrong:
                raise ValidationError(
                    self.env._(
                        '"%s" is not a website, like www.example.com.', wrong[0][:100]
                    )
                )
            if len(words) > MAX_SITES:
                raise ValidationError(
                    self.env._("Fill in %s websites at most.", MAX_SITES)
                )

    @api.depends("embed_sites", "short_code", "type_ids")
    def _compute_embed_html(self):
        """Once saved: what somebody copies before that shows an empty frame when they then press Close."""
        for invite in self:
            code, saved = invite.short_code or "", invite._origin
            changed = [
                f for f in ("embed_sites", "short_code") if invite[f] != saved[f]
            ]
            if not saved or changed or not saved._get_embed_sources():
                invite.embed_html = False
                continue
            address = urlsplit(invite._get_embed_url())
            kinds = invite.type_ids
            invite.embed_html = str(
                SNIPPET.format(
                    id=f"appointments-{code}",
                    src=address.geturl(),
                    origin=f"{address.scheme}://{address.netloc}",
                    title=kinds.name if len(kinds) == 1 else self.env._("Appointments"),
                )
            )

    def action_get_html(self):
        """The button saves. From the Share screen that opens again, now with the HTML."""
        if self.env.context.get("pan_share"):
            return self._get_share_action()
        return None

    def _get_embed_url(self):
        self.ensure_one()
        return f"{self.get_base_url()}/book/embed/{self.short_code or ''}"
