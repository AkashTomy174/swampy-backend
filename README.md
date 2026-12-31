# Backend (Django + DRF)

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo          # SAMPLE admin, partners, products, 120 days of sales
python manage.py runserver          # http://127.0.0.1:8000
python manage.py test
```

`seed_demo --admin-only` creates just the demo admin. Both refuse to run on a server.
`manage.py` turns `DJANGO_DEBUG` on by default for local work; the web server does not, and refuses
to start without `DJANGO_SECRET_KEY` and `POSTGRES_DB`. See `.env.example` for every setting.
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
| POST `/api/auth/password-reset/` | anyone | `{email}`; emails a link if the account exists, same answer either way |
| POST `/api/auth/password-reset/confirm/` | anyone | `{uid, token, password}` |
| GET `/api/products/` | anyone | products shown on the website, without prices |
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

Login (10 per minute), partner requests and password resets (5 per hour), quote requests (10 per
hour) and status checks (20 per minute) are rate limited per visitor. Django's own admin is
at `/django-admin/`.

## Deploy (Railway)

1. New project from this repo, plus a PostgreSQL database. `railway.json` has the build, migrate,
   start and health check commands.
2. Attach a volume to the API service at `/data` and set `MEDIA_ROOT=/data/media`, or product photos
   are lost at each deploy.
3. Set the variables in `.env.example`.
4. Railway blocks SMTP below its Pro plan. On a smaller plan no email goes out until
   `saamvy/notify.py` uses an email service's HTTPS API instead.
5. In the service's shell: `python manage.py createsuperuser` for the first admin, then
   `python manage.py seed_demo --products-only` for the four products. Set their real prices in the
   admin panel.
6. Turn on database backups.

Keep one worker and one replica: the rate limits are counted in memory.
