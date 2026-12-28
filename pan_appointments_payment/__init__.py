# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import logging

from . import controllers, models

_logger = logging.getLogger(__name__)


def uninstall_hook(env):
    """What was paid is booked first. What is still coming, or reserved, is for a person from now on."""
    ours = env["payment.transaction"].search(
        [("pan_booking_id", "!=", False), ("state", "in", models.booking.WAITING)],
        order="id",
    )
    for transaction in ours:
        if transaction.state == "done" and not transaction.is_post_processed:
            try:
                with env.cr.savepoint():
                    transaction._post_process()
            except Exception:
                _logger.exception("Payment %s was not handled", transaction.reference)
    for transaction in ours:
        if transaction.state != "done" or not transaction.is_post_processed:
            transaction.pan_booking_id._leave_payment(transaction)
    app = env["ir.module.module"]._get("pan_appointments")
    if app.state == "to remove":
        ours.pan_booking_id._move_activities()
    env["pan.appointment.type"]._close_paid()
