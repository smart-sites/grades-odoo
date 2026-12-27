# Publishing Grades.com Reviews on the Odoo Apps store

The module is free (LGPL-3), so there is no price, no seller contract and no payout setup. apps.odoo.com reads the
module straight from this public GitHub repository, one branch per Odoo version: `17.0` and `18.0`.

## Before you submit

1. On both branches, the pure-Python tests pass: `pip install requests pytest && pytest -q tests`.
2. Ideally, run the Odoo tests once per version on a local Odoo with PostgreSQL (not run yet, see README > Tests):
   `odoo-bin -d test_grades -i grades_reviews --test-enable --test-tags /grades_reviews --stop-after-init`
3. Optional but recommended: add a banner screenshot `grades_reviews/static/description/banner.png` (560 x 280 px,
   the Settings > Sales > Grades.com Reviews block or the order chatter with a Grades.com note) and list it first in
   `"images"` in `__manifest__.py` on both branches. Without it the store shows the icon.

## Steps on apps.odoo.com (needs a browser and an Odoo.com account)

1. Sign in at https://apps.odoo.com with the Odoo.com account that should own the listing
   (suggested: support@grades.com).
2. Open https://apps.odoo.com/apps/upload ("Upload" in the top menu).
3. In **Repository URL**, enter the branch for Odoo 18 and click **Submit**:

   ```
   ssh://git@github.com/smart-sites/grades-odoo.git#18.0
   ```

   The repository is public, so no deploy key is needed. (For a private repository you would give the GitHub user
   `online-odoo` read access.)
4. Back on the upload page, add the second branch the same way:

   ```
   ssh://git@github.com/smart-sites/grades-odoo.git#17.0
   ```

5. Wait for the scan (a few minutes; the page lists the repository with its status). The module appears under
   **My Apps** (https://apps.odoo.com/apps/dashboard/apps) as **Grades.com Reviews**, one entry per version.
6. Open each entry, check the page (name, summary, icon, description from `static/description/index.html`, license
   LGPL-3, price Free), and click **Publish** if it is not published automatically.
7. New commits on `17.0` / `18.0` are picked up automatically; bump `version` in `__manifest__.py`
   (`18.0.1.0.1`, ...) for each release so the store shows the update.

## Listing text (already in the module)

The store builds the page from the module itself, so nothing needs to be typed. For reference:

| Field | Value |
|---|---|
| Technical name | `grades_reviews` |
| Name | Grades.com Reviews |
| Summary | Ask every customer for a Google review after a sale is delivered or invoiced, with Grades.com |
| Category | Sales/Sales |
| Author | Grades.com |
| Website | https://www.grades.com/integrations |
| Support | support@grades.com |
| License | LGPL-3 |
| Price | Free (no `price` key in the manifest) |
| Depends | `sale` |
| Versions | 17.0 (`17.0.1.0.0`), 18.0 (`18.0.1.0.0`) |

Description (from `static/description/index.html`, short form for any field that asks for one):

> Ask every customer for a Google review after a sale, straight from Odoo. When a Sales Order is fully invoiced
> (or fully delivered, if you use Inventory), Grades.com Reviews queues one review request through Grades.com,
> which emails or texts your customer a link to your review page on Google and the other review sites you chose.
> Off until an administrator turns it on; the same request for every customer; at most one request per customer
> within a window you choose; every result noted in the order's chatter. No review text is stored in Odoo.

Keywords, if a field asks: Grades.com, reviews, Google reviews, review requests, customer reviews, reputation,
sales order.
