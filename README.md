# Grades.com Reviews for Odoo

Ask every customer for a Google review after a sale, straight from Odoo. When a **Sales Order** is fully
invoiced (or fully delivered, if you use Inventory), the `grades_reviews` module queues one review request through
[Grades.com](https://www.grades.com), which emails (or texts) the customer a link to your review page on Google and
the other review sites you chose.

- Odoo 17 (this branch, `17.0`) and Odoo 18 (branch `18.0`), Community and Enterprise. Depends only on Sales.
- Off until an administrator turns it on.
- The same request for every customer: no rating question first, no filtering by satisfaction, nothing offered
  in return.
- At most one request per customer (company) within a window you choose (90 days by default), and never two for
  the same order.
- Customers without an email address or phone number are skipped.
- Every result is noted in the order's chatter. No review text is ever stored in Odoo.
- Free, LGPL-3.

## Install

From the Odoo Apps store, or by hand: put the `grades_reviews` folder of the branch that matches your Odoo version
in your addons path, update the apps list and install **Grades.com Reviews**.

```bash
git clone -b 17.0 https://github.com/smart-sites/grades-odoo
# add grades-odoo to --addons-path, then:
odoo-bin -d your_db -i grades_reviews
```

## Set up

1. You need a Grades.com account with Review Generation: https://www.grades.com
2. Open https://my.grades.com/connect and create an API key with the `reviews:write` and `companies:read` scopes.
   It starts with `gk_live_`.
3. In Odoo, open **Settings > Sales > Grades.com Reviews** (administrators only).
4. Paste the key into **Grades.com API key** and click **Test connection**. It lists the businesses your key can
   reach (it reads only, it sends nothing). Copy the right ID into **Grades.com business ID**.
5. Choose **When to ask**: when the order is fully invoiced (default) or fully delivered (needs Inventory).
6. Set **Wait before sending (hours)**, 0 to 720 (default 24), and **Ask the same customer at most once every
   (days)**, 1 to 365 (default 90).
7. Turn on **Send Grades.com review requests** and save.

The wording, the review sites, the reminders and the sender name come from your campaign in Grades.com
(**Review Generation** in https://my.grades.com).

## How it works

A scheduled action (**Grades.com: send review requests**, every 15 minutes):

1. Finds confirmed orders that are fully invoiced (`invoice_status = invoiced`) or fully delivered
   (`delivery_status = full`), were confirmed after sending was turned on, and have no request yet.
2. Adds one row per order to **Sales > Configuration > Grades.com Review Requests**: *Queued*, or *Skipped* with
   the reason (no email address or phone number, or the customer was asked within the window), noted in the
   order's chatter.
3. Sends the queued rows to Grades.com and notes the result in the chatter: queued at Grades.com (with the request
   ID), or why not (for example the customer opted out, was asked recently at Grades.com, or the plan's monthly
   limit was reached). If Grades.com cannot be reached, the row is tried again an hour later, three attempts at most.
   A declined, skipped or failed request does not count for the window.

Turning sending off skips requests that have not gone out yet.

## What data is sent to Grades.com

One `POST https://app.grades.com/api/v1/companies/{business}/review-requests` per request:

| Field | Value |
|---|---|
| `contact.name` | The order's customer name |
| `contact.email` | The customer's email, else the customer company's email |
| `contact.phone` | The customer's mobile or phone, else the company's |
| `contact.external_id` | `odoo:<database>:res.partner:<company id>`, so Grades.com keeps one contact per customer |
| `external_ref` | `odoo:<database>:sale.order:<order id>`; the same reference never sends twice |
| `delay_minutes` | Your wait, in minutes |

Nothing else: no amounts, products, addresses or notes. The API key is stored in `ir.config_parameter`
(readable only by the Settings group) and sent only in the `Authorization` header. Grades.com texts a customer only
when that customer's consent to texts is on record in Grades.com, and every message has an unsubscribe link or STOP.

## Tests

- `tests/` at the repo root: the pure-Python parts (API client and decisions) with a stand-in for the Grades.com
  API. They run without Odoo:

  ```bash
  pip install requests pytest && pytest -q tests
  ```

- `grades_reviews/tests/`: Odoo tests of the whole flow (cron, queue, chatter, window, admin-only key) with a fake
  client. They need an Odoo server and PostgreSQL:

  ```bash
  odoo-bin -d test_grades -i grades_reviews --test-enable --test-tags /grades_reviews --stop-after-init
  ```

## Support

support@grades.com

License: LGPL-3 (see LICENSE).
