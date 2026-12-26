# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

CHOICES = ("select", "radio", "checkbox")


class AppointmentQuestion(models.Model):
    _name = "pan.appointment.question"
    _description = "Appointment Question"
    _order = "sequence, id"

    name = fields.Char("Question", required=True, translate=True)
    active = fields.Boolean(default=True)
    sequence = fields.Integer(default=10)
    question_type = fields.Selection(
        [
            ("char", "One Line"),
            ("text", "Several Lines"),
            ("phone", "Phone Number"),
            ("select", "Dropdown"),
            ("radio", "One Choice"),
            ("checkbox", "Several Choices"),
        ],
        "Type",
        default="char",
        required=True,
    )
    question_required = fields.Boolean("Required")
    placeholder = fields.Char(translate=True)
    extra_comment = fields.Html("Explanation", translate=True)
    answer_ids = fields.One2many(
        "pan.appointment.answer", "question_id", "Choices", copy=True
    )
    is_default = fields.Boolean("On New Types")
    is_reusable = fields.Boolean(
        "Reusable", default=True, help="Offered when adding a question to a type."
    )
    type_ids = fields.Many2many(
        "pan.appointment.type", "pan_appointment_type_question_rel", string="Types"
    )
    input_ids = fields.One2many("pan.appointment.answer.input", "question_id")

    @api.model_create_multi
    def create(self, vals_list):
        questions = super().create(vals_list)
        # Not only when it is sent: a default in the context does the same
        questions._check_types()
        return questions

    def write(self, vals):
        result = super().write(vals)
        if vals.get("type_ids"):
            self._check_types()
        return result

    def _check_types(self):
        """A question on the form of a type is a change of that type."""
        self.type_ids.check_access("write")

    @api.constrains("question_type", "answer_ids")
    def _check_answers(self):
        for question in self:
            if question.question_type in CHOICES and not question.answer_ids:
                raise ValidationError(
                    self.env._('Add choices to the question "%s".', question.name)
                )

    @api.ondelete(at_uninstall=False)
    def _unlink_except_answered(self):
        if self.sudo().input_ids:
            raise UserError(
                self.env._("Customers have answered this question. Archive it instead.")
            )


class AppointmentAnswer(models.Model):
    _name = "pan.appointment.answer"
    _description = "Appointment Question Choice"
    _order = "sequence, id"

    question_id = fields.Many2one(
        "pan.appointment.question", required=True, index=True, ondelete="cascade"
    )
    sequence = fields.Integer(default=10)
    name = fields.Char("Choice", required=True, translate=True)

    def write(self, vals):
        result = super().write(vals)
        # Odoo looks before the change only: not onto somebody else's question
        self.check_access("write")
        return result

    @api.ondelete(at_uninstall=False)
    def _unlink_except_chosen(self):
        if (
            self.env["pan.appointment.answer.input"]
            .sudo()
            .search_count([("value_answer_id", "in", self.ids)], limit=1)
        ):
            raise UserError(
                self.env._(
                    "A customer has chosen this. It can be renamed, not deleted."
                )
            )


class AppointmentAnswerInput(models.Model):
    """What a customer answered. Several choices are several of these."""

    _name = "pan.appointment.answer.input"
    _description = "Appointment Answer"
    _order = "booking_id, question_id, id"
    _rec_name = "question_id"

    booking_id = fields.Many2one(
        "pan.appointment.booking", required=True, index=True, ondelete="cascade"
    )
    question_id = fields.Many2one(
        "pan.appointment.question", required=True, index=True, ondelete="restrict"
    )
    question_type = fields.Selection(
        related="question_id.question_type", string="Question Type"
    )
    value_answer_id = fields.Many2one(
        "pan.appointment.answer",
        "Choice",
        index=True,
        ondelete="restrict",
        domain="[('question_id', '=', question_id)]",
    )
    value_text = fields.Text("Text")
    value = fields.Char("Answer", compute="_compute_value")
    type_id = fields.Many2one(related="booking_id.type_id", store=True, index=True)
    partner_id = fields.Many2one(related="booking_id.partner_id", store=True)

    def write(self, vals):
        result = super().write(vals)
        self.check_access("write")
        return result

    @api.depends("value_answer_id.name", "value_text")
    def _compute_value(self):
        for answer in self:
            answer.value = answer.value_answer_id.name or answer.value_text
