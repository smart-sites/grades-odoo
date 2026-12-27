"""Settings > Sales > Grades.com Reviews. Values live in ir.config_parameter, which only administrators
(Settings group) can read; the API key field is limited to that group as well."""

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from ..lib import logic
from ..lib.client import GradesClient, GradesError, business_id


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    grades_enabled = fields.Boolean(
        "Send Grades.com review requests", config_parameter=logic.PARAM_ENABLED, groups="base.group_system"
    )
    grades_api_key = fields.Char(
        "Grades.com API key", config_parameter=logic.PARAM_API_KEY, groups="base.group_system",
        help="Create a key with the reviews:write and companies:read scopes at https://my.grades.com/connect.",
    )
    grades_business_id = fields.Char(
        "Grades.com business ID", config_parameter=logic.PARAM_BUSINESS, groups="base.group_system"
    )
    grades_trigger = fields.Selection(
        [("invoiced", "When the order is fully invoiced"), ("delivered", "When the order is fully delivered")],
        string="Ask for a review", config_parameter=logic.PARAM_TRIGGER, default="invoiced",
        groups="base.group_system",
    )
    grades_delay_hours = fields.Integer(
        "Wait before sending (hours)", config_parameter=logic.PARAM_DELAY, default=24, groups="base.group_system"
    )
    grades_window_days = fields.Integer(
        "Ask the same customer at most once every (days)", config_parameter=logic.PARAM_WINDOW, default=90,
        groups="base.group_system",
    )
    grades_delivery_available = fields.Boolean(compute="_compute_grades_delivery_available")

    def _compute_grades_delivery_available(self):
        available = "delivery_status" in self.env["sale.order"]._fields
        for record in self:
            record.grades_delivery_available = available

    @api.constrains("grades_delay_hours", "grades_window_days")
    def _check_grades_numbers(self):
        for record in self:
            if not 0 <= record.grades_delay_hours <= logic.MAX_DELAY_HOURS:
                raise ValidationError(_("Wait before sending must be between 0 and %s hours.", logic.MAX_DELAY_HOURS))
            if not 1 <= record.grades_window_days <= logic.MAX_WINDOW_DAYS:
                raise ValidationError(_("The window must be between 1 and %s days.", logic.MAX_WINDOW_DAYS))

    def set_values(self):
        params = self.env["ir.config_parameter"].sudo()
        was_enabled = logic.read_settings(params.get_param)["enabled"]
        is_admin = self.env.user.has_group("base.group_system")
        if is_admin and self.grades_enabled:
            if self.grades_trigger == "delivered" and not self.grades_delivery_available:
                raise UserError(_("'When the order is fully delivered' needs the Inventory app."))
            if not (self.grades_api_key or "").strip():
                raise UserError(_("Add the Grades.com API key before turning sending on."))
            try:
                business_id(self.grades_business_id)
            except GradesError as error:
                raise UserError(str(error)) from None
        super().set_values()
        if not is_admin:
            return
        if self.grades_enabled:
            if not was_enabled or not params.get_param(logic.PARAM_SINCE):
                # Orders confirmed before this moment are never asked.
                params.set_param(logic.PARAM_SINCE, fields.Datetime.to_string(fields.Datetime.now()))
        elif was_enabled:
            params.set_param(logic.PARAM_SINCE, False)
            self.env["grades.review.request"]._skip_waiting()

    def action_grades_test_connection(self):
        """Lists the businesses the key can reach. Reads only, sends nothing."""
        self.ensure_one()
        if not self.env.user.has_group("base.group_system"):
            raise UserError(_("Only administrators can test the Grades.com connection."))
        settings = logic.read_settings(self.env["ir.config_parameter"].sudo().get_param)
        key = self.grades_api_key or settings["api_key"]
        try:
            businesses = GradesClient(key, settings["base_url"]).list_businesses()
        except GradesError as error:
            raise UserError(str(error)) from None
        lines = [
            "%s: %s" % (b.get("name") or "", b.get("uuid") or b.get("id") or "") for b in businesses[:20]
        ] or [_("The key works, but it reaches no business yet.")]
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Grades.com: the key works"),
                "message": "\n".join(lines),
                "sticky": True,
                "type": "success",
            },
        }
