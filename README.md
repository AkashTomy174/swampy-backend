# Backend (Django + DRF)

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo          # SAMPLE admin, partners, products, 120 days of sales
python manage.py runserver          # http://127.0.0.1:8000
python manage.py test
```

`seed_demo --admin-only` creates just the demo admin. Never run `seed_demo` on the live database.
Settings come from environment variables: `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`,
`DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, and `POSTGRES_DB` / `POSTGRES_USER` /
`POSTGRES_PASSWORD` / `POSTGRES_HOST` / `POSTGRES_PORT` to switch from SQLite to PostgreSQL.

Emails (`saamvy/notify.py`): admins hear about new partner requests and enquiries, and applicants
hear when their request is accepted or rejected (with the reason). Without `EMAIL_HOST` they are
printed in the runserver console. To send for real set `EMAIL_HOST`, `EMAIL_PORT` (587),
`EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` (1), `DEFAULT_FROM_EMAIL`, and `SITE_URL`
(the site's address, used in the links). `NOTIFY_EMAILS` (comma separated) picks who gets the admin
alerts; empty means every active admin. A failed send is logged and never fails the request.

## Apps

- `accounts` – `User` (email login, role admin or partner), `PartnerProfile` (request and
  account: status pending / approved / rejected, enabled flag, reject reason), `ActivityLog`.
  A partner's login is active only when approved and enabled, so disabling also stops tokens
  already issued.
- `catalog` – `Product` with EN/ML/HI names and descriptions, price per kg, photo, shown on
  website flag. Delete is soft so past sales keep their product.
- `sales` – `SaleEntry` (manual entries with created/updated by and time), `Enquiry` (the
  site's quote form), report and analytics helpers, reportlab PDFs, `seed_demo`.

## Endpoints

| Method and path | Who | What |
| --- | --- | --- |
| POST `/api/auth/login/` | anyone | `{email, password}` → `{access, refresh, user}`; errors carry `code`: invalid, pending, rejected, disabled |
| POST `/api/auth/refresh/` | anyone | new access token |
| GET `/api/auth/me/` | signed in | current user |
| POST `/api/partners/request/` | anyone | partner request (creates an inactive login); 409 `exists` |
| GET `/api/partners/request-status/?email=` | anyone | none / pending / approved / rejected (+ reason) / disabled |
| GET `/api/products/` | anyone | products shown on the website |
| `/api/admin/products/` (+ `/{id}/`) | admin | list, add (multipart for photo), edit, delete |
| GET `/api/admin/partners/` | admin | all requests and partners with sales totals |
| POST `/api/admin/partners/{id}/approve\|reject\|enable\|disable/` | admin | reject takes `{reason}` |
| `/api/admin/sales/` (+ `/{id}/`) | admin | entry log (`?limit=`), add, edit, delete |
| GET `/api/admin/sales/report/?from&to&partner_id&product_id&channel` | admin | rows + totals (`partner_id=direct` for direct buyers) |
| GET `/api/admin/sales/report.pdf?…` | admin | same report as PDF |
| GET `/api/admin/analytics/?from&to` | admin | totals vs previous period, by day, product, channel, partner |
| GET `/api/admin/activity/` | admin | activity log |
| GET `/api/partner/sales/?from&to` | partner | own sales, totals, by day, by product |
| GET `/api/partner/sales/report.pdf?from&to` | partner | own report as PDF |
| POST `/api/enquiries/` | anyone | quote form |

Login and partner requests are rate limited (10 per minute, 5 per hour). Django's own admin is
at `/django-admin/`.

Not done yet: password reset, deployment settings (Gunicorn, Nginx, HTTPS).
