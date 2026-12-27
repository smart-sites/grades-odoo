from odoo import fields, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    grades_review_request_ids = fields.One2many(
        "grades.review.request", "order_id", string="Grades.com review requests", readonly=True, copy=False
    )
