{
    "name": "Grades.com Reviews",
    "version": "18.0.1.0.0",
    "summary": "Ask every customer for a Google review after a sale is delivered or invoiced, with Grades.com",
    "description": """
Grades.com Reviews for Odoo
===========================

Queues one Grades.com review request when a Sales Order is fully delivered or fully invoiced.
Grades.com emails (or texts) the customer a link to the business's review page on Google and the
other review sites it chose. Off until an administrator turns it on; the same request for every
customer; at most one request per customer within a window; results noted in the order's chatter.
""",
    "category": "Sales/Sales",
    "author": "Grades.com",
    "website": "https://www.grades.com/integrations",
    "support": "support@grades.com",
    "license": "LGPL-3",
    "depends": ["sale"],
    "data": [
        "security/ir.model.access.csv",
        "data/ir_cron.xml",
        "views/grades_review_request_views.xml",
        "views/res_config_settings_views.xml",
    ],
    "images": ["static/description/icon.png"],
    "external_dependencies": {"python": ["requests"]},
    "installable": True,
    "application": False,
}
