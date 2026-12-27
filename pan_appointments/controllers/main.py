# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import defaultdict
from datetime import date, timedelta

from babel.dates import get_day_names
from dateutil.relativedelta import relativedelta

from odoo import fields, http
from odoo.http import request
from odoo.tools import format_date, format_time
from odoo.tools.misc import babel_locale_parse, get_lang

from ..tools import day_start, to_local
from .common import Access, clean, to_int, to_moment


class AppointmentController(Access, http.Controller):
    """Finding a time: which types there are, and when each is free."""

    @http.route("/appointments", type="http", auth="public", website=True, sitemap=True)
    def types(self, **kwargs):
        Kind = request.env["pan.appointment.type"].sudo()
        kinds = Kind.search(Kind._get_page_domain())
        return self._render_types(kinds)

    def _render_types(self, kinds, link=None):
        kinds = kinds.filtered(lambda k: k.active and not self._is_abroad(k))
        return self._render(
            "pan_appointments.types_page",
            {"kinds": kinds, "no_footer": bool(link)},
            link,
        )

    @http.route(
        "/book/<string:code>", type="http", auth="public", website=True, sitemap=False
    )
    def invite(self, code, **kwargs):
        link = self._get_link(code)
        self._open_frame(link)
        return self._open_link(self._again(link))

    @http.route(
        "/book/embed/<string:code>",
        type="http",
        auth="public",
        website=True,
        sitemap=False,
    )
    def embed(self, code, **kwargs):
        """The same in a frame on another website."""
        link = self._get_link(code)
        request.params["embed"] = "1"
        self._open_frame(link)
        if not self._is_framed():
            raise request.not_found()
        return self._open_link(self._again(link))

    def _get_link(self, code):
        Invite = request.env["pan.appointment.invite"].sudo()
        return Invite.search([("short_code", "=", clean(code))], limit=1)

    def _open_link(self, link):
        kinds = link.type_ids.filtered("active")
        if not kinds:
            raise request.not_found()
        if len(kinds) == 1:
            return self._go(f"/appointments/{kinds.id}", link)
        return self._render_types(kinds, link)

    @http.route(
        "/appointments/<int:type_id>",
        type="http",
        auth="public",
        website=True,
        sitemap=False,
    )
    def pick(self, type_id, invite=None, who=None, places=None, tz=None, **kwargs):
        kind, link = self._get_type(type_id, invite)
        if self._is_abroad(kind):
            return self._render("pan_appointments.abroad_page", {"kind": kind}, link)
        return self._render_pick(kind, link, who, places, tz)

    def _render_pick(self, kind, link, who=None, places=None, tz=None, booking=None):
        people = self._get_who(kind, link)
        max_places = self._get_max_places(kind, link)
        chosen = to_int(who)
        if len(people) == 1:
            chosen = people.id
        tz = self._get_tz(kind, tz)
        # Back from the form: the calendar opens on the day they had
        start = to_moment(request.params.get("start"))
        return self._render(
            "pan_appointments.pick_page",
            {
                "kind": kind,
                "company": kind._get_company(),
                "booking": booking,
                "people": people if kind.assign != "auto" else people.browse(),
                "chosen": chosen if chosen in people.ids else 0,
                "max_places": max_places,
                "places": min(max(to_int(places, 1), 1), max_places),
                "tz": tz,
                "day": str(to_local(start, tz).date()) if start else None,
                "timezones": request.env["pan.appointment.type"]
                ._fields["tz"]
                ._description_selection(request.env),
                "location": kind._get_location(),
                "preview": not (kind._is_on_page() or link or booking),
                "taken": request.params.get("taken"),
            },
            link,
        )

    @http.route(
        "/appointments/<int:type_id>/times",
        type="jsonrpc",
        auth="public",
        website=True,
        readonly=True,
    )
    def times(
        self, type_id, month=None, invite=None, who=None, places=1, tz=None,
        token=None, lang=None, **kwargs,
    ):  # fmt: skip
        """One month as the page draws it: weeks of days, each with its free times."""
        self._use_lang(lang)
        booking = self._get_booking(token) if token else None
        if booking and booking.type_id.id == type_id:
            kind, link = self._in_context(booking.type_id), booking.invite_id
            places = booking.places
        else:
            booking = None
            kind, link = self._get_type(type_id, invite)
            places = min(max(to_int(places, 1), 1), self._get_max_places(kind, link))
        if self._is_abroad(kind):
            raise request.not_found()
        tz = self._get_tz(kind, tz)
        people = self._get_who(kind, link, who)
        first, last = kind._get_window()
        opening, closing = to_local(first, tz).date(), to_local(last, tz).date()
        shown = self._read_month(month)
        if not shown:
            # The month with the first free time, so that nobody has to look for it
            found = kind._get_first_free(first, people, places, booking)
            shown = to_local(found, tz).date() if found else opening
        shown = min(max(shown, opening), closing).replace(day=1)
        until = shown + relativedelta(months=1)
        free = kind._get_free(
            day_start(shown, tz), day_start(until, tz), people, places, booking
        )
        days = defaultdict(list)
        for start, _stop, ids in free:
            days[to_local(start, tz).date()].append(
                {
                    "start": start.strftime("%Y-%m-%dT%H:%M"),
                    "label": format_time(
                        request.env, start, tz=tz, time_format="short"
                    ),
                    "who": ids if kind.assign == "time_first" else [],
                }
            )
        return {
            "title": format_date(request.env, shown, date_format="LLLL y"),
            "weekdays": self._get_weekdays(),
            "weeks": self._get_weeks(shown, until, days),
            "previous": self._month(shown - timedelta(days=1))
            if shown > opening
            else False,
            "next": self._month(until) if until <= closing else False,
            "tz": tz,
        }

    def _month(self, day):
        return day.strftime("%Y-%m")

    def _read_month(self, month):
        try:
            year, number = clean(month).split("-")
            shown = date(int(year), int(number), 1)
        except ValueError:
            return None
        return shown if 1970 < shown.year < 9000 else None

    def _get_first_weekday(self):
        return int(get_lang(request.env).week_start) - 1

    def _get_weekdays(self):
        names = get_day_names(
            "abbreviated", locale=babel_locale_parse(request.env.lang)
        )
        first = self._get_first_weekday()
        return [names[(first + n) % 7] for n in range(7)]

    def _get_weeks(self, first, until, days):
        day = first - timedelta(days=(first.weekday() - self._get_first_weekday()) % 7)
        weeks = []
        while day < until:
            week = []
            for _n in range(7):
                inside = first <= day < until
                week.append(
                    {
                        "date": fields.Date.to_string(day),
                        "day": day.day if inside else "",
                        "label": format_date(
                            request.env, day, date_format="EEEE d MMMM"
                        ),
                        "times": days.get(day, []) if inside else [],
                    }
                )
                day += timedelta(days=1)
            weeks.append(week)
        return weeks

    @http.route(
        "/appointments/<int:type_id>/image/<string:what>/<int:record_id>",
        type="http",
        auth="public",
        sitemap=False,
    )
    def image(self, type_id, what, record_id, invite=None, **kwargs):
        """The picture of a type, or of a person or resource a visitor can choose there."""
        kind, link = self._get_type(type_id, invite)
        if what == "type":
            record, field = kind, "image_512"
        elif kind.show_avatars and what == kind.based_on:
            record = link._get_who(kind).filtered(lambda r: r.id == record_id)
            field = "avatar_128" if what == "users" else "image_128"
        else:
            record, field = None, None
        if not record:
            raise request.not_found()
        return (
            request.env["ir.binary"]
            ._get_image_stream_from(record.sudo(), field)
            .get_response()
        )
