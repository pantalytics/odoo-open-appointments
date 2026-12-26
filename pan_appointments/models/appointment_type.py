# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.addons.base.models.res_partner import _tz_get
from odoo.exceptions import UserError, ValidationError
from odoo.tools import is_html_empty

from ..tools import to_utc


class AppointmentType(models.Model):
    _name = "pan.appointment.type"
    _description = "Appointment Type"
    _inherit = ["mail.thread", "mail.activity.mixin", "image.mixin"]
    _order = "sequence, id"

    name = fields.Char(required=True, translate=True, tracking=True)
    active = fields.Boolean(default=True, tracking=True)
    sequence = fields.Integer(default=10)
    company_id = fields.Many2one(
        "res.company", default=lambda self: self.env.company, index=True
    )
    is_published = fields.Boolean(
        "Published",
        copy=False,
        tracking=True,
        help="On the page with all appointments. Without it only who has a link can book.",
    )
    user_id = fields.Many2one(
        "res.users",
        "Responsible",
        default=lambda self: self.env.user,
        domain="[('share', '=', False)]",
        help="Is told about bookings without a person, and is the contact for the customer.",
    )

    # When
    category = fields.Selection(
        [
            ("recurring", "Every Week"),
            ("punctual", "Every Week in a Period"),
            ("custom", "Fixed Times"),
            ("anytime", "Any Time"),
        ],
        "Availability",
        default="recurring",
        required=True,
    )
    slot_ids = fields.One2many(
        "pan.appointment.slot", "type_id", "Opening Hours", copy=True
    )
    start_datetime = fields.Datetime("From")
    end_datetime = fields.Datetime("Until")
    tz = fields.Selection(
        _tz_get,
        "Time Zone",
        required=True,
        default=lambda self: self._get_default_tz(),
    )
    duration = fields.Float(default=1.0, required=True)
    interval = fields.Float(
        "Start Every",
        default=0.5,
        required=True,
        help="The time between two moments that are offered.",
    )
    min_schedule_hours = fields.Float("Book Ahead", default=1.0)
    max_schedule_days = fields.Integer("Up To", default=30)
    min_cancellation_hours = fields.Float("Move or Cancel Until", default=1.0)

    # Who or what
    based_on = fields.Selection(
        [("users", "People"), ("resources", "Resources")],
        "Book",
        default="users",
        required=True,
    )
    user_ids = fields.Many2many(
        "res.users",
        "pan_appointment_type_user_rel",
        string="People",
        domain="[('share', '=', False)]",
        default=lambda self: self.env.user,
    )
    resource_ids = fields.Many2many(
        "pan.appointment.resource",
        "pan_appointment_type_resource_rel",
        string="Resources",
    )
    assign = fields.Selection(
        [
            ("auto", "Automatically"),
            ("who_first", "Customer, before the time"),
            ("time_first", "Customer, after the time"),
        ],
        "Assign",
        default="auto",
        required=True,
    )
    respect_working_hours = fields.Boolean(
        "Within Working Hours",
        default=True,
        help="Only when the person works. Time off always counts.",
    )
    manage_capacity = fields.Boolean(
        "Ask for How Many People", help="The customer says for how many it is."
    )
    user_capacity = fields.Integer(
        "Places per Person",
        default=1,
        required=True,
        help="Bookings of the same time with the same person, for a class or a tour.",
    )
    customer_limit = fields.Integer("Open Bookings per Customer", help="0 is no limit.")

    # Booking
    auto_confirm = fields.Boolean("Confirm Automatically", default=True)
    manual_above = fields.Float(
        "By Hand Above",
        default=1.0,
        help="Once more than this part of all resources is taken, somebody confirms by hand.",
    )
    allow_guests = fields.Boolean()
    phone_required = fields.Boolean("Phone Number Required")
    question_ids = fields.Many2many(
        "pan.appointment.question",
        "pan_appointment_type_question_rel",
        string="Questions",
        default=lambda self: self.env["pan.appointment.question"].search(
            [("is_default", "=", True)]
        ),
    )
    country_ids = fields.Many2many(
        "res.country",
        string="Countries",
        help="Only visitors from here can book. Empty: everybody.",
    )
    location_id = fields.Many2one("res.partner", "Location")
    videocall = fields.Selection([("discuss", "Odoo Discuss")], "Video Call")
    reminder_ids = fields.Many2many(
        "calendar.alarm",
        string="Reminders",
        default=lambda self: self.env["calendar.alarm"].search(
            [("pan_default_reminder", "=", True)]
        ),
    )

    # On the page
    message_intro = fields.Html("Introduction", translate=True)
    message_confirmation = fields.Html("After Booking", translate=True)
    hide_duration = fields.Boolean()
    hide_timezone = fields.Boolean()
    show_avatars = fields.Boolean("Show Pictures")
    no_sender = fields.Boolean(compute="_compute_no_sender")
    booked_template_id = fields.Many2one(
        "mail.template",
        "Booked Email",
        domain="[('model', '=', 'pan.appointment.booking')]",
        help="Empty: the standard one.",
    )
    cancelled_template_id = fields.Many2one(
        "mail.template",
        "Cancelled Email",
        domain="[('model', '=', 'pan.appointment.booking')]",
        help="Empty: the standard one.",
    )

    invite_ids = fields.Many2many(
        "pan.appointment.invite", "pan_appointment_invite_type_rel", string="Links"
    )
    booking_ids = fields.One2many("pan.appointment.booking", "type_id", "Bookings")
    booking_count = fields.Integer(compute="_compute_booking_counts")
    request_count = fields.Integer(compute="_compute_booking_counts")
    url = fields.Char(compute="_compute_url")

    _duration_positive = models.Constraint(
        "CHECK(duration > 0)", "The duration has to be more than 0."
    )
    _interval_positive = models.Constraint(
        "CHECK(interval >= 0.08)", "Start every 5 minutes or more."
    )
    _capacity_positive = models.Constraint(
        "CHECK(user_capacity > 0)", "The places per person have to be 1 or more."
    )
    _hours_positive = models.Constraint(
        """CHECK(min_schedule_hours >= 0 AND min_cancellation_hours >= 0
                 AND max_schedule_days > 0 AND customer_limit >= 0)""",
        "Hours cannot be below 0, and customers can book at least 1 day ahead.",
    )
    _manual_above_part = models.Constraint(
        "CHECK(manual_above >= 0 AND manual_above <= 1)",
        "The part of the capacity is between 0% and 100%.",
    )

    def _compute_booking_counts(self):
        Booking = self.env["pan.appointment.booking"]
        coming = [("type_id", "in", self.ids), ("stop", ">", fields.Datetime.now())]
        counts = {
            (kind.id, state): count
            for kind, state, count in Booking._read_group(
                coming, ["type_id", "state"], ["__count"]
            )
        }
        for kind in self:
            kind.request_count = counts.get((kind.id, "request"), 0)
            kind.booking_count = kind.request_count + sum(
                counts.get((kind.id, state), 0)
                for state in ("booked", "attended", "no_show")
            )

    def _compute_url(self):
        for kind in self:
            kind.url = (
                f"{kind.get_base_url()}/appointments/{kind.id}" if kind.id else False
            )

    @api.model
    def _get_default_tz(self):
        """The clock on the wall of the company. UTC is what somebody has who never chose one."""
        company = self.env.company
        zones = (
            self.env.user.tz,
            company.partner_id.tz,
            company.resource_calendar_id.tz,
        )
        return next((tz for tz in zones if tz and tz != "UTC"), "UTC")

    @api.constrains("booked_template_id", "cancelled_template_id")
    def _check_templates(self):
        """A template is filled in as superuser: one of another model would show what is in that."""
        templates = self.sudo().booked_template_id | self.sudo().cancelled_template_id
        if any(t.model != "pan.appointment.booking" for t in templates):
            raise ValidationError(
                self.env._("Choose an email template that is for appointments.")
            )

    @api.constrains("category", "duration", "slot_ids")
    def _check_duration(self):
        """45 for 45 minutes is 45 hours, and no time would ever be free."""
        if self.env.context.get("pan_appointment_import"):
            return
        for kind in self.filtered(lambda t: t.category in ("recurring", "punctual")):
            hours = [s.end_hour - s.start_hour for s in kind.slot_ids]
            if hours and round(kind.duration - max(hours), 2) > 0:
                raise ValidationError(
                    self.env._("The duration is longer than the opening hours.")
                )

    @api.constrains("category", "start_datetime", "end_datetime")
    def _check_period(self):
        for kind in self.filtered(lambda t: t.category == "punctual"):
            if not (kind.start_datetime and kind.end_datetime):
                raise ValidationError(self.env._("Fill in from when and until when."))
            if kind.start_datetime >= kind.end_datetime:
                raise ValidationError(self.env._("The period ends before it starts."))

    @api.model_create_multi
    def create(self, vals_list):
        if self.env.su and self.env.context.get("pan_appointment_import"):
            # The hours, people and questions of a type come after it: no defaults in between
            empty = dict.fromkeys(
                ("slot_ids", "user_ids", "question_ids", "reminder_ids"), []
            )
            vals_list = [{**empty, **vals} for vals in vals_list]
        else:
            vals_list = [
                {"slot_ids": [], **vals} if vals.get("category") == "custom" else vals
                for vals in vals_list
            ]
        kinds = super().create(vals_list)
        # Not what was sent: a default in the context publishes as well
        self._check_publish([{"is_published": k.is_published} for k in kinds])
        return kinds

    def write(self, vals):
        self._check_publish([vals])
        result = super().write(vals)
        if "reminder_ids" in vals:
            domain = [
                ("type_id", "in", self.ids),
                ("state", "=", "booked"),
                ("start", ">", fields.Datetime.now()),
            ]
            self.env["pan.appointment.booking"].sudo().search(
                domain
            )._schedule_reminders()
        return result

    def _check_publish(self, vals_list):
        """A user makes types of their own to share by link, only an administrator puts one on the page."""
        if (
            any(vals.get("is_published") for vals in vals_list)
            and not self.env.su
            and not self.env.user.has_group("pan_appointments.group_manager")
        ):
            raise UserError(self.env._("Only an administrator can publish."))

    @api.ondelete(at_uninstall=False)
    def _unlink_except_booked(self):
        if (
            self.env["pan.appointment.booking"]
            .sudo()
            .search_count([("type_id", "in", self.ids)], limit=1)
        ):
            raise UserError(self.env._("This type has bookings. Archive it instead."))

    def copy_data(self, default=None):
        vals_list = super().copy_data(default)
        for kind, vals in zip(self, vals_list):
            if "name" not in (default or {}):
                vals["name"] = self.env._("%s (copy)", kind.name)
        return vals_list

    @api.model
    def _get_default_slots(self):
        """Monday to Friday, in the morning and in the afternoon."""
        return [
            {"weekday": str(day), "start_hour": start, "end_hour": end}
            for day in range(1, 6)
            for start, end in ((9.0, 12.0), (13.0, 17.0))
        ]

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        if "slot_ids" in fields_list and values.get("category") != "custom":
            values.setdefault(
                "slot_ids",
                [fields.Command.create(slot) for slot in self._get_default_slots()],
            )
        return values

    @api.onchange("category")
    def _onchange_category(self):
        """Hours of a week mean nothing as fixed times, and the other way around."""
        wanted = "unique" if self.category == "custom" else "recurring"
        wrong = self.slot_ids.filtered(lambda s: s.slot_type != wanted)
        self.slot_ids -= wrong
        if wanted == "recurring" and self.category != "anytime" and not self.slot_ids:
            self.slot_ids = [
                fields.Command.create(slot) for slot in self._get_default_slots()
            ]

    def _get_location(self):
        """The address in one line, as a customer can put it in a map."""
        self.ensure_one()
        partner = self.location_id.sudo()
        if not partner:
            return ""
        address = partner._display_address(without_company=True)
        parts = [partner.name or partner.parent_id.name, *address.split("\n")]
        return ", ".join(part.strip() for part in parts if part and part.strip())

    def _get_company(self):
        return self.company_id or self.env.company

    @api.depends("company_id.email", "user_id.email", "user_ids.email")
    def _compute_no_sender(self):
        """Nobody to send the mails: customers hear nothing."""
        for kind in self:
            people = (kind.user_id | kind.user_ids).sudo()
            sender = kind._get_company().sudo().email or any(people.mapped("email"))
            kind.no_sender = not sender

    def _has_intro(self):
        return not is_html_empty(self.message_intro)

    # Buttons

    def action_share(self):
        """A new link to these types, or the one that is there with the same choices."""
        invite = self.env["pan.appointment.invite"]._get_or_create(self)
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Share"),
            "res_model": "pan.appointment.invite",
            "res_id": invite.id,
            "view_mode": "form",
            "views": [(self.env.ref("pan_appointments.invite_form_share").id, "form")],
            "target": "new",
        }

    def action_preview(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_url",
            "url": f"/appointments/{self.id}",
            "target": "new",
        }

    def action_bookings(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "pan_appointments.booking_action"
        )
        action["domain"] = [("type_id", "=", self.id)]
        action["context"] = {"default_type_id": self.id}
        return action

    def action_toggle_published(self):
        for kind in self:
            kind.is_published = not kind.is_published


class AppointmentSlot(models.Model):
    """Opening hours of one day of the week, or one fixed time."""

    _name = "pan.appointment.slot"
    _description = "Appointment Opening Hours"
    _order = "type_id, slot_type, weekday, start_hour, start_datetime, id"

    type_id = fields.Many2one(
        "pan.appointment.type", required=True, index=True, ondelete="cascade"
    )
    category = fields.Selection(related="type_id.category")
    based_on = fields.Selection(related="type_id.based_on")
    slot_type = fields.Selection(
        [("recurring", "Every Week"), ("unique", "Once")],
        default="recurring",
        required=True,
    )
    weekday = fields.Selection(
        [
            ("1", "Monday"),
            ("2", "Tuesday"),
            ("3", "Wednesday"),
            ("4", "Thursday"),
            ("5", "Friday"),
            ("6", "Saturday"),
            ("7", "Sunday"),
        ],
        "Day",
        default="1",
    )
    start_hour = fields.Float("From", default=9.0)
    end_hour = fields.Float("To", default=17.0)
    start_datetime = fields.Datetime("Start")
    end_datetime = fields.Datetime("End")
    allday = fields.Boolean("All Day")
    # Archived ones as well: without anybody it would read as for everybody
    user_ids = fields.Many2many(
        "res.users", string="Only With", context={"active_test": False}
    )
    resource_ids = fields.Many2many(
        "pan.appointment.resource", string="Only For", context={"active_test": False}
    )

    @api.constrains(
        "slot_type", "weekday", "start_hour", "end_hour", "start_datetime",
        "end_datetime",
    )  # fmt: skip
    def _check_times(self):
        for slot in self:
            if slot.slot_type == "unique":
                if not slot.start_datetime or not slot.end_datetime:
                    raise ValidationError(self.env._("Fill in the start and the end."))
                if slot.start_datetime > slot.end_datetime or (
                    slot.start_datetime == slot.end_datetime and not slot.allday
                ):
                    raise ValidationError(self.env._("It ends before it starts."))
            elif not slot.weekday:
                raise ValidationError(self.env._("Choose a day."))
            elif not 0 <= slot.start_hour < slot.end_hour <= 24:
                raise ValidationError(
                    self.env._(
                        "Opening hours are between 0:00 and 24:00 and end later than they start."
                    )
                )

    @api.onchange("start_datetime")
    def _onchange_start_datetime(self):
        if self.start_datetime and (
            not self.end_datetime or self.end_datetime <= self.start_datetime
        ):
            self.end_datetime = fields.Datetime.add(
                self.start_datetime, hours=self.type_id.duration or 1
            )

    def _get_moment(self):
        """Start and stop of a fixed time. A whole day is one on the clock of the type."""
        self.ensure_one()
        if not self.allday:
            return self.start_datetime, self.end_datetime
        midnight = {"hour": 0, "minute": 0, "second": 0, "microsecond": 0}
        tz = self.type_id.tz
        first = self.start_datetime.replace(**midnight)
        last = fields.Datetime.add(self.end_datetime.replace(**midnight), days=1)
        return to_utc(first, tz), to_utc(last, tz)
