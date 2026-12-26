# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import re
from datetime import datetime

from odoo.http import request
from odoo.tools import email_normalize, email_split

from ..models.question import CHOICES
from ..tools import valid_tz

MAX_TEXT = 2000
MAX_GUESTS = 10


def to_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def to_moment(value):
    """The UTC moment the page sent, or None: anybody can send anything."""
    try:
        moment = datetime.strptime(value or "", "%Y-%m-%dT%H:%M")
    except (TypeError, ValueError):
        return None
    return moment if 1970 < moment.year < 9000 else None


def clean(value, length=200):
    text = value if isinstance(value, str) else ""
    return text.replace("\x00", "").strip()[:length]


class Access:
    """What a visitor may see. Everything else is simply not there."""

    def _get_type(self, type_id, invite=None):
        """The type and the link it was reached with, both as superuser, or a page that is not there."""
        kind = request.env["pan.appointment.type"].sudo().browse(type_id).exists()
        link = request.env["pan.appointment.invite"].sudo()._get_by_token(clean(invite))
        link = link if link and link.active and kind in link.type_ids else link.browse()
        staff = request.env.user._is_internal() and kind.with_user(
            request.env.user
        ).has_access("read")
        if not kind or not kind.active or not (link or kind.is_published or staff):
            raise request.not_found()
        return self._in_context(kind), link

    def _get_booking(self, token):
        booking = (
            request.env["pan.appointment.booking"]
            .sudo()
            .search([("token", "=", clean(token))], limit=1)
            if token
            else None
        )
        if not booking:
            raise request.not_found()
        return self._in_context(booking)

    def _in_context(self, record):
        company = (record.company_id or request.env.company).sudo()
        return record.with_context(
            allowed_company_ids=company.ids, pan_online=True
        ).with_company(company)

    def _is_abroad(self, kind):
        """Outside the countries of the type. Who cannot be placed is let through."""
        country = request.geoip.country_code
        return bool(
            country
            and kind.country_ids
            and country not in kind.country_ids.mapped("code")
        )

    def _get_tz(self, kind, tz=None):
        """The clock the times are shown by: that of the place somebody goes to, or their own."""
        if kind.hide_timezone:
            return kind.tz
        return (
            valid_tz(tz)
            or (kind.location_id and kind.tz)
            or valid_tz(request.cookies.get("tz"))
            or kind.tz
        )

    def _get_who(self, kind, link, who=None):
        """The people or resources to look at: all of the link, or the one the customer chose."""
        everybody = link._get_who(kind)
        if kind.assign == "auto" or not who:
            return everybody
        return everybody.filtered(lambda r: r.id == to_int(who))

    def _get_max_places(self, kind, link):
        """How many people a customer can come with."""
        if not kind.manage_capacity:
            return 1
        if kind.based_on == "users":
            return min(kind.user_capacity, 100)
        resources = link._get_who(kind)
        if kind.assign != "auto":
            return min(max(resources.mapped("capacity"), default=1), 100)
        groups = [
            sum((r._get_linked() & resources).mapped("capacity")) for r in resources
        ]
        return min(max(groups, default=1), 100)

    # What was filled in

    def _read_form(self, kind, post):
        """``(values, errors)`` of the form. ``errors``: the name of a field and what is wrong with it."""
        _ = request.env._
        errors = {}
        values = {
            "contact_name": clean(post.get("name"), 100),
            "email": email_normalize(clean(post.get("email"), 200)) or "",
            "phone": clean(post.get("phone"), 40),
        }
        name = values["contact_name"].lower()
        if not name or "://" in name or "www." in name:
            # Nobody is called like a website: that is somebody who wants our mail to advertise theirs
            errors["name"] = _("Fill in your name.")
        if "." not in values["email"].rpartition("@")[2]:
            errors["email"] = _("Fill in a valid email address.")
        if values["phone"] and not self._is_phone(values["phone"]):
            errors["phone"] = _("Fill in a valid phone number.")
        elif kind.phone_required and not values["phone"]:
            errors["phone"] = _("Fill in your phone number.")
        guests = []
        if kind.allow_guests:
            text = clean(post.get("guests"), MAX_TEXT)
            words = [w for w in re.split(r"[\s,;]+", text) if w]
            guests = [email_normalize(w) for w in words]
            if not all(g and "." in g.rpartition("@")[2] for g in guests):
                errors["guests"] = _("Fill in valid email addresses.")
            elif len(guests) > MAX_GUESTS:
                errors["guests"] = _("You can bring %s guests at most.", MAX_GUESTS)
            guests = [g for g in dict.fromkeys(guests) if g and g != values["email"]]
        answers = self._read_answers(kind, post, errors)
        return values, guests, answers, errors

    def _is_phone(self, text):
        return bool(re.fullmatch(r"\+?[0-9 ().\-/]{5,40}", text)) and (
            sum(c.isdigit() for c in text) >= 5
        )

    def _read_answers(self, kind, post, errors):
        _ = request.env._
        answers = []
        form = request.httprequest.form
        for question in kind.question_ids.filtered("active"):
            name = f"question_{question.id}"
            if question.question_type in CHOICES:
                wanted = {to_int(v) for v in form.getlist(name)}
                chosen = question.answer_ids.filtered(lambda a: a.id in wanted)
                if question.question_type != "checkbox":
                    chosen = chosen[:1]
                answers += [
                    {"question_id": question.id, "value_answer_id": a.id}
                    for a in chosen
                ]
                empty = not chosen
            else:
                text = clean(post.get(name), MAX_TEXT)
                empty = not text
                if text and question.question_type == "phone":
                    if not self._is_phone(text):
                        errors[name] = _("Fill in a valid phone number.")
                if text:
                    answers.append({"question_id": question.id, "value_text": text})
            if empty and question.question_required:
                errors[name] = _("Answer this question.")
        return answers

    def _find_partner(self, kind, values, tz):
        """The contact with this address, or a new one. What is known of somebody is not changed, nor shown."""
        user = request.env.user
        email = values["email"]
        # Of the type only: which company it becomes without one depends on who is free
        companies = kind.sudo().company_id.parent_ids
        mine = user.partner_id.sudo()
        if (
            not user._is_public()
            and mine.email_normalized == email
            and (not mine.company_id or mine.company_id in companies)
        ):
            return mine
        Partner = request.env["res.partner"].sudo()
        found = Partner.search(
            [
                ("email_normalized", "=", email),
                ("company_id", "in", [False, *companies.ids]),
            ],
            limit=1,
            order="id",
        )
        return found or Partner.create(
            {
                "name": values.get("contact_name") or email_split(email)[0],
                "email": email,
                "phone": values.get("phone"),
                "lang": request.env.lang,
                "tz": tz,
            }
        )
