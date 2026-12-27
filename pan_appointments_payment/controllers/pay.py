# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import http
from odoo.addons.pan_appointments.controllers.booking import (
    BookingController,
    OverLimit,
)
from odoo.addons.payment.controllers.portal import PaymentPortal
from odoo.exceptions import ValidationError
from odoo.http import request

from ..models.booking import WAITING

MAX_REMEMBERED = 10


class AppointmentPayment(BookingController):
    """Paying for an appointment, with the form of Odoo. What it costs is what the booking says."""

    @http.route()
    def booking(self, token, new=None, late=None, **kwargs):
        booking = self._get_booking(token)
        if booking._is_to_pay():
            self._open_frame(booking.invite_id)
            if self._is_framed():
                # Banks do not let their pages be framed: paying is in a window of its own
                return self._render_pay(self._in_context(self._again(booking)))
            return self._private(
                request.redirect(f"/appointments/booking/{booking.token}/pay")
            )
        return super().booking(token, new=new, late=late, **kwargs)

    def _go_booked(self, booking):
        """This browser may give it up later without a word, see below."""
        if booking._is_to_pay():
            tokens = request.session.get("pan_to_pay") or []
            request.session["pan_to_pay"] = [*tokens, booking.token][-MAX_REMEMBERED:]
        return super()._go_booked(booking)

    def _check_limits(self, kind, partner, emails):
        """Away from the payment page, and now another time: the first one is not in the way of who left it. Known by
        the browser that made it, as anybody can type an address."""
        try:
            return super()._check_limits(kind, partner, emails)
        except OverLimit as error:
            limit = error
        left = request.env["pan.appointment.booking"].sudo().search(
            [
                ("token", "in", request.session.get("pan_to_pay") or []),
                ("type_id", "=", kind.id),
                ("partner_id", "=", partner.id),
                ("state", "=", "unpaid"),
            ],
            order="id",
        )  # fmt: skip
        for booking in left:
            booking._lock_payment()
            if any(t.state not in ("cancel", "error") for t in booking.transaction_ids):
                # A payment was started, and may still come in. They choose on the page of that one
                limit.booking = limit.booking or booking
                continue
            booking.write({"state": "cancelled"})
            try:
                return super()._check_limits(kind, partner, emails)
            except OverLimit:
                continue
        raise limit

    def _is_own(self, booking):
        """Anybody can type the address of a customer. Their cards and address are for who is logged in as them."""
        user = request.env.user
        return not user._is_public() and user.partner_id == booking.partner_id

    def _get_payment_options(self, booking):
        website = getattr(request, "website", None)
        extra = {"website_id": website.id} if website else {}
        report = {}
        providers = (
            request.env["payment.provider"]
            .sudo()
            ._get_compatible_providers(
                booking.company_id.id,
                booking.partner_id.id,
                booking.amount_total,
                currency_id=booking.currency_id.id,
                report=report,
                **extra,
            )
        )
        methods = (
            request.env["payment.method"]
            .sudo()
            ._get_compatible_payment_methods(
                providers.ids,
                booking.partner_id.id,
                currency_id=booking.currency_id.id,
                report=report,
                **extra,
            )
        )
        Token = request.env["payment.token"].sudo()
        tokens = Token
        saving = dict.fromkeys(providers.ids, False)
        if self._is_own(booking):
            tokens = Token._get_available_tokens(providers.ids, booking.partner_id.id)
            saving = PaymentPortal._compute_show_tokenize_input_mapping(providers)
        return {
            "providers_sudo": providers,
            "payment_methods_sudo": methods,
            "tokens_sudo": tokens,
            "show_tokenize_input_mapping": saving,
            "availability_report": report,
        }

    @http.route(
        "/appointments/booking/<string:token>/pay",
        type="http",
        auth="public",
        website=True,
        sitemap=False,
        methods=["GET"],
    )
    def pay(self, token, other=None, **kwargs):
        booking = self._get_booking(token)
        if not booking._is_to_pay():
            return self._private(
                request.redirect(f"/appointments/booking/{booking.token}")
            )
        return self._render_pay(booking, other)

    def _render_pay(self, booking, other=None):
        transactions = booking.transaction_ids.sorted("id")
        waiting = transactions.filtered(lambda t: t.state in WAITING)[-1:]
        free = booking._can_be_paid()
        paid = waiting.state in ("authorized", "done")
        values = {
            "booking": booking,
            "kind": booking.type_id,
            "company": booking.company_id,
            "when": booking._format_when(booking.tz, request.env.lang),
            "free": free or paid,
            "waiting": waiting if not other or paid else waiting.browse(),
            "failed": transactions[-1:].state in ("cancel", "error"),
            "until": booking._is_kept()
            and booking._format_kept_until(request.env.lang),
        }
        if values["free"] and not values["waiting"] and not self._is_framed():
            values.update(
                self._get_payment_options(booking),
                amount=booking.amount_total,
                currency=booking.currency_id,
                partner_id=booking.partner_id.id,
                reference_prefix=self._get_reference(booking),
                transaction_route=f"/appointments/booking/{booking.token}/transaction?price={booking.amount_total}",
                landing_route=f"/appointments/booking/{booking.token}?new=1",
                access_token="",
            )
        return self._private(
            self._render("pan_appointments_payment.pay_page", values, booking.invite_id)
        )

    def _get_reference(self, booking):
        return f"APT{booking.id}"

    @http.route(
        "/appointments/booking/<string:token>/transaction",
        type="jsonrpc",
        auth="public",
        website=True,
        sitemap=False,
    )
    def transaction(
        self,
        token,
        provider_id=None,
        payment_method_id=None,
        token_id=None,
        flow=None,
        tokenization_requested=False,
        **kwargs,
    ):
        """The amount, currency and customer the browser sends along are not looked at."""
        booking = self._get_booking(token)
        booking._start_payment()
        # Not to trust, only to see whether the page is old: the office may have changed the number of people
        seen = request.httprequest.args.get("price")
        if seen and seen != str(booking.amount_total):
            raise ValidationError(
                request.env._("The price has changed. Reload the page.")
            )
        options = self._get_payment_options(booking)
        own = self._is_own(booking)
        known = (
            token_id in options["tokens_sudo"].ids
            if flow == "token"
            else flow in ("redirect", "direct")
            and provider_id in options["providers_sudo"].ids
            and payment_method_id in options["payment_methods_sudo"].ids
        )
        if not known:
            raise ValidationError(request.env._("Choose another way to pay."))
        if flow == "token":
            chosen = options["tokens_sudo"].filtered(lambda t: t.id == token_id)
            provider_id = chosen.provider_id.id
        transaction = PaymentPortal()._create_transaction(
            provider_id=provider_id,
            payment_method_id=payment_method_id,
            token_id=token_id,
            amount=booking.amount_total,
            currency_id=booking.currency_id.id,
            partner_id=booking.partner_id.id,
            flow=flow,
            tokenization_requested=bool(tokenization_requested) and own,
            landing_route=f"/appointments/booking/{booking.token}?new=1",
            reference_prefix=self._get_reference(booking),
            custom_create_values={"pan_booking_id": booking.id},
        )
        if not own:
            transaction.write(
                {
                    "partner_name": booking.contact_name,
                    "partner_email": booking.email,
                    "partner_phone": booking.phone,
                    "partner_address": False,
                    "partner_zip": False,
                    "partner_city": False,
                    "partner_state_id": False,
                    "tokenize": False,
                }
            )
        return transaction._get_processing_values()

    @http.route(
        "/appointments/booking/<string:token>/release",
        type="http",
        auth="public",
        website=True,
        sitemap=False,
        methods=["POST"],
    )
    def release(self, token, **kwargs):
        """Another time instead. This one is free for others at once."""
        booking = self._get_booking(token)
        kind, link = booking.type_id, booking.invite_id
        booking._lock_payment()
        if not booking._is_to_pay() or any(
            t.state in ("authorized", "done") for t in booking.transaction_ids
        ):
            return request.redirect(f"/appointments/booking/{booking.token}")
        booking.write({"state": "cancelled"})
        return request.redirect(
            f"/appointments/{kind.id}?invite={link.token or ''}&places={booking.places}"
        )
