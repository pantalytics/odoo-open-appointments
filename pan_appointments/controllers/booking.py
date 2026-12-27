# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import uuid
from datetime import timedelta

from psycopg2.errors import UniqueViolation

from odoo import fields, http
from odoo.exceptions import ConcurrencyError, UserError
from odoo.fields import Domain
from odoo.http import request

from ..models.booking import OPEN
from ..models.booking_places import SlotTaken
from ..tools import day_start, to_local
from .common import Access, clean, to_int, to_moment
from .main import AppointmentController

ONE_MINUTE = timedelta(minutes=1)
# Every one of these is a mail to an address that a visitor typed
MAX_A_DAY = 10
MAX_MOVES = 10


class OverLimit(Exception):
    """Enough for one address. ``booking``: their own that is in the way, when this browser made it."""

    def __init__(self, text, booking=None):
        super().__init__(text)
        self.booking = booking


class BookingController(Access, http.Controller):
    """Booking a time, and what the customer does with it afterwards."""

    @http.route(
        "/appointments/<int:type_id>/details",
        type="http",
        auth="public",
        website=True,
        sitemap=False,
    )
    def details(self, type_id, start=None, invite=None, **kwargs):
        kind, link = self._get_type(type_id, invite)
        moment = to_moment(start)
        if not moment or self._is_abroad(kind):
            return self._go(f"/appointments/{type_id}", link)
        user = request.env.user
        filled = {}
        if not user._is_public():
            filled = {
                "name": user.partner_id.name,
                "email": user.partner_id.email,
                "phone": user.partner_id.phone,
            }
        return self._render_details(kind, link, moment, kwargs, filled)

    def _render_details(self, kind, link, start, post, filled, errors=None, taken=None):
        """The form. After an error with everything as it was, and other times when this one is taken."""
        tz = self._get_tz(kind, post.get("tz"))
        places = min(
            max(to_int(post.get("places"), 1), 1),
            self._get_max_places(kind, link),
        )
        chosen = self._get_who(kind, link, post.get("who"))
        others = []
        if taken:
            day = to_local(start, tz).date()
            free = kind._get_free(
                day_start(day, tz),
                day_start(day + timedelta(days=1), tz),
                chosen,
                places,
            )
            others = [
                (s.strftime("%Y-%m-%dT%H:%M"), self._format(kind, s, e, tz))
                for s, e, _ids in free
            ]
        stop = next(
            (
                e
                for s, e, _ids in kind._get_free(
                    start, start + ONE_MINUTE, chosen, places
                )
            ),
            None,
        )
        if not stop and (own := self._get_own(kind, start, taken and filled)):
            # Back in the browser after booking, or a second form while the first was on its way
            return request.redirect(f"/appointments/booking/{own.token}")
        if not stop and not taken:
            return self._go(
                f"/appointments/{kind.id}",
                link,
                tz=tz,
                taken=1,
                start=start.strftime("%Y-%m-%dT%H:%M"),
            )
        return self._render(
            "pan_appointments.details_page",
            {
                "kind": kind,
                "company": kind._get_company(),
                "start": start.strftime("%Y-%m-%dT%H:%M"),
                "when": stop and self._format(kind, start, stop, tz),
                "tz": tz,
                "places": places,
                "who": to_int(post.get("who")) if kind.assign != "auto" else 0,
                "chosen": chosen if kind.assign != "auto" and post.get("who") else None,
                "location": kind._get_location(),
                "questions": kind.question_ids.filtered("active"),
                # Always a new one, never one that was sent along: who knows the key of a form can open what is booked
                # with it. The browser has the old form still when it sends that twice
                "key": uuid.uuid4().hex,
                "filled": filled,
                "answers": {
                    name: request.httprequest.form.getlist(name)
                    for name in request.httprequest.form
                    if name.startswith("question_")
                },
                "errors": errors or {},
                "taken": taken,
                "others": others,
            },
            link,
        )

    def _get_own(self, kind, start, post=None):
        """Their own appointment, when that is in the way. The session knows, an email address alone opens nothing.
        With another address it is for somebody else, who has to hear that the time is taken."""
        booked = request.session.get("pan_booked") or {}
        if booked.get("time") != [kind.id, str(start)]:
            return None
        own = kind.env["pan.appointment.booking"].sudo()
        own = own.search(
            [("token", "=", booked["token"]), ("state", "!=", "cancelled")], limit=1
        )
        if post and clean(post.get("email")).lower() != (own.email or "").lower():
            return None
        return own

    def _format(self, kind, start, stop, tz):
        booking = kind.env["pan.appointment.booking"].new(
            {"type_id": kind.id, "start": start, "stop": stop}
        )
        return booking._format_when(tz, request.env.lang)

    @http.route(
        "/appointments/<int:type_id>/book",
        type="http",
        auth="public",
        methods=["POST"],
        website=True,
        sitemap=False,
    )
    def book(self, type_id, start=None, invite=None, key=None, **post):
        kind, link = self._get_type(type_id, invite)
        return self._book(kind, link, start, key, post)

    @http.route(
        "/appointments/<int:type_id>/book/embed",
        type="http",
        auth="public",
        methods=["POST"],
        website=True,
        sitemap=False,
        csrf=False,
    )
    def book_embed(self, type_id, start=None, invite=None, key=None, **post):
        """From a frame on another website, where there is no session for a token to belong to. There is nothing to
        abuse either: who is signed in is not looked at, so it does no more than anybody can from anywhere."""
        request.params["embed"] = "1"
        kind, link = self._get_type(type_id, invite)
        if not self._is_framed():
            raise request.not_found()
        return self._book(kind, link, start, key, post)

    def _is_human(self):
        """reCAPTCHA or Turnstile, when the company has it. Not on the route itself: that answers with an error page and
        everything typed is gone. An answer of theirs counts once, and Odoo runs this again after a conflict."""
        if not getattr(request, "pan_human", False):
            try:
                request.env["ir.http"]._verify_request_recaptcha_token(
                    "pan_appointment"
                )
            except UserError:
                return False
            request.pan_human = True
        return True

    def _book(self, kind, link, start, key, post):
        moment = to_moment(start)
        Booking = kind.env["pan.appointment.booking"].sudo()
        key = clean(key, 64)
        done = Booking.search([("key", "=", key)], limit=1) if key else Booking
        if done:
            # Pressed twice, or sent again after a bad connection
            return self._go_booked(done)
        if not moment or not key or self._is_abroad(kind) or post.get("website"):
            # The last one is a field nobody sees: only a robot fills it in
            return self._go(f"/appointments/{kind.id}", link)
        values, guests, answers, errors = self._read_form(kind, post)
        if not errors and not self._is_human():
            errors["captcha"] = request.env._(
                "The check against robots did not work. Try again."
            )
        if errors:
            return self._render_details(kind, link, moment, post, post, errors)
        tz = self._get_tz(kind, post.get("tz"))
        places = min(
            max(to_int(post.get("places"), 1), 1), self._get_max_places(kind, link)
        )
        who = self._get_who(kind, link, post.get("who"))
        try:
            # A contact is only kept with a booking
            with request.env.cr.savepoint():
                partner = self._find_partner(kind, values, tz)
                self._check_limits(kind, partner, [values["email"], *guests])
                booking = Booking._book_online(
                    kind,
                    moment,
                    who,
                    places,
                    {
                        **values,
                        "partner_id": partner.id,
                        "guest_ids": [
                            (4, self._find_partner(kind, {"email": g}, tz).id)
                            for g in guests
                        ],
                        "answer_ids": [(0, 0, a) for a in answers],
                        "invite_id": link.id,
                        "tz": tz,
                        "lang": request.env.lang,
                        "key": key,
                    },
                )
        except UniqueViolation as error:
            if "key_unique" not in (error.diag.constraint_name or ""):
                raise
            # The same form at the same moment: once more, and then it is found above
            raise ConcurrencyError(str(error)) from error
        except OverLimit as error:
            if error.booking:
                return self._go(f"/appointments/booking/{error.booking.token}")
            errors["email"] = error.args[0]
            return self._render_details(kind, link, moment, post, post, errors)
        except SlotTaken as error:
            return self._render_details(
                kind, link, moment, post, post, taken=error.args[0]
            )
        request.session["pan_booked"] = {
            "time": [kind.id, str(moment)],
            "token": booking.token,
        }
        return self._go_booked(booking)

    def _go_booked(self, booking):
        return self._go(f"/appointments/booking/{booking.token}", new=1)

    def _check_limits(self, kind, partner, emails):
        Booking = kind.env["pan.appointment.booking"].sudo()
        now = fields.Datetime.now()
        for email in emails:
            today = [
                ("create_date", ">", now - timedelta(days=1)),
                "|",
                ("email", "=", email),
                ("guest_ids.email_normalized", "=", email),
            ]
            if Booking.search_count(today, limit=MAX_A_DAY) >= MAX_A_DAY:
                raise OverLimit(
                    request.env._(
                        "There are too many bookings with this email address today."
                    )
                )
        if not kind.customer_limit:
            return
        kind.env["pan.appointment.lock"].sudo()._take([f"partner-{partner.id}"])
        coming = Booking._get_holding_domain(OPEN) & Domain(
            [
                ("type_id", "=", kind.id),
                ("partner_id", "=", partner.id),
                ("stop", ">", now),
            ]
        )
        if Booking.search_count(coming) >= kind.customer_limit:
            raise OverLimit(
                request.env._(
                    "You have appointments already. Move or cancel one of them first."
                )
            )

    # Afterwards. Only a button changes something: mail programs open every link by themselves

    @http.route(
        "/appointments/booking/<string:token>",
        type="http",
        auth="public",
        website=True,
        sitemap=False,
    )
    def booking(self, token, new=None, late=None, **kwargs):
        booking = self._get_booking(token)
        self._open_frame(booking.invite_id)
        booking = self._in_context(self._again(booking))
        return self._private(
            self._render(
                "pan_appointments.booking_page",
                {
                    "booking": booking,
                    "kind": booking.type_id,
                    "company": booking.company_id,
                    "when": booking._format_when(booking.tz, request.env.lang),
                    "location": booking.type_id._get_location(),
                    "can_change": booking._can_change(),
                    "contact": booking.user_id or booking.type_id.user_id,
                    "new": new,
                    "late": late,
                },
                booking.invite_id,
            )
        )

    @http.route(
        "/calendar/view/<string:token>",
        type="http",
        auth="public",
        website=True,
        sitemap=False,
        methods=["GET"],
    )
    def link_from_before(self, token, **kwargs):
        """The link in a mail that Enterprise sent. Migrate gave the booking the token of its meeting, and that is the
        only one that opens it: the meeting of a booking made here has one that guests and colleagues can read."""
        booking = self._get_booking(token)
        return self._private(request.redirect(f"/appointments/booking/{booking.token}"))

    def _private(self, response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
        return response

    @http.route(
        "/appointments/booking/<string:token>/appointment.ics",
        type="http",
        auth="public",
        sitemap=False,
    )
    def calendar_file(self, token, **kwargs):
        booking = self._get_booking(token)
        ics = booking.state == "booked" and booking._get_ics()
        if not ics:
            raise request.not_found()
        return request.make_response(
            ics,
            [
                ("Content-Type", "text/calendar; charset=utf-8"),
                ("Content-Disposition", 'attachment; filename="appointment.ics"'),
            ],
        )

    @http.route(
        "/appointments/booking/<string:token>/move",
        type="http",
        auth="public",
        website=True,
        sitemap=False,
        methods=["GET"],
    )
    def move(self, token, tz=None, **kwargs):
        booking = self._get_booking(token)
        kind = self._in_context(booking.type_id)
        if not booking._can_change() or not kind.active:
            return request.redirect(f"/appointments/booking/{token}?late=1")
        return self._private(
            AppointmentController()._render_pick(
                kind,
                booking.invite_id,
                who=self._get_current(booking),
                tz=tz or booking.tz,
                booking=booking,
            )
        )

    def _get_current(self, booking):
        return booking.user_id.id or booking.line_ids.resource_id[:1].id

    @http.route(
        "/appointments/booking/<string:token>/moved",
        type="http",
        auth="public",
        website=True,
        sitemap=False,
        methods=["POST"],
    )
    def moved(self, token, start=None, who=None, **kwargs):
        booking = self._get_booking(token)
        kind, moment = self._in_context(booking.type_id), to_moment(start)
        often = booking.move_count >= MAX_MOVES
        if often or not booking._can_change() or not kind.active:
            return request.redirect(f"/appointments/booking/{token}?late=1")
        try:
            if not moment:
                raise SlotTaken("")
            with request.env.cr.savepoint():
                booking._move_online(
                    moment, self._get_who(kind, booking.invite_id, who)
                )
        except SlotTaken:
            return request.redirect(f"/appointments/booking/{token}/move?taken=1")
        return request.redirect(f"/appointments/booking/{token}?new=1")

    @http.route(
        "/appointments/booking/<string:token>/cancel",
        type="http",
        auth="public",
        website=True,
        sitemap=False,
        methods=["POST"],
    )
    def cancel(self, token, reason=None, **kwargs):
        booking = self._get_booking(token)
        if booking.state == "cancelled":
            return request.redirect(f"/appointments/booking/{token}")
        if not booking._can_change():
            return request.redirect(f"/appointments/booking/{token}?late=1")
        booking._cancel(clean(reason, 500) or False)
        return request.redirect(f"/appointments/booking/{token}")
