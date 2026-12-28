# Open Appointments

Customers book a time online, for Odoo 19 Community. [docs/DESIGN.md](docs/DESIGN.md) is the goal and the decisions; read it first.
One of the open apps, next to Helpdesk, Planning and others.

## Layout

| Path | What |
|---|---|
| `pan_appointments/models/appointment_type_slots.py` | Which times are free |
| `pan_appointments/models/booking_places.py` | Locking, and the one check every booking and move ends in |
| `pan_appointments/controllers/` | The pages for customers |
| `pan_appointments_timeline/` | The timeline, on the Gantt view of Open Planning; `pan_appointments` never needs it |
| `pan_appointments/controllers/embed.py` | How a page is sent: who may frame it, and what a link on it carries along |
| `pan_appointments_website/` | Per website, publish switch, menu item, site map, block. Installs itself with Website |
| `docs/SCENARIOS.md` | One line per expectation, with how it was run |
| `tools/` | The checks below |

## Checks

```bash
tools/ci_test.sh                          # Docker: official odoo:19.0 image, with Chrome added; DEMO=1 for demo data
ODOO_SRC=/path/to/odoo ODOO_PYTHON=/path/to/python tools/ci_test.sh   # no Docker
OPEN_PLANNING=/path/to/odoo-open-planning tools/ci_test.sh             # the timeline too; else it says that it did not run
BASE_REF=origin/main tools/ci_version_bump.sh
ruff check . && ruff format --check .     # the version in .github/workflows/ci.yml
BASE=http://127.0.0.1:8069 DB=appointments node tools/e2e/run.cjs   # a running Odoo with demo data, admin/admin
BASE=http://127.0.0.1:8069 DB=appointments node tools/e2e/timeline.cjs   # the same for the timeline
# also embed.cjs, website.cjs (needs Website) and hasty.cjs
```

CI does not run the e2e scripts: run them by hand.

## Rules

- Every new way to book or move ends in `_check_free`. A change there keeps `test_concurrent.py` green.
- What a visitor sends is only a wish: the server works out again what is free, who is allowed and what it costs in places.
- A page for visitors never shows what a type without a link, a known contact or a full calendar is about.
- Nothing changes on a GET: mail programs open every link.
- Opening hours are the clock on the wall of the type, the database is UTC: every conversion goes through `tools.py`.
- `RAW` in the context switches our checks off for our own nested writes. It is an object, so RPC cannot send it. Keep it so.
- Fields we add to Odoo's models carry the `pan_` prefix.
- Bump `version` in the manifest on every change once there is a release.
- A scenario in docs/SCENARIOS.md stays `todo` until it ran. README.md promises nothing that is not proven there.
- A test proves behaviour: it fails without the change. Never weaken or skip one to get green.
- Nothing in a test or a lab sends real mail.
- Every text on the screen has a Dutch translation (`test_dutch.py`).
- A Python file stays under 500 lines.
- English for code, commits and docs. Short, standard Odoo words on the screen. No em-dashes in user-facing text.
  Public repository: no customer names, hosts, personal data or secrets.

## Odoo Enterprise's code

Odoo Enterprise's code is confidential: never open, search, copy, quote or
summarize it, even if you can reach it. That covers `odoo/enterprise`, `+e`
source archives, the files of an Enterprise database or container, and pieces
of it in a chat, issue or search result. The same goes for another vendor's
app for the same job.

Work from Odoo's public documentation (note the page and the date in
`docs/PARITY.md`), Community's code, OCA code within its licence and with
credit, and what users say they need. Names and types of fields in a database
that is migrated are for the migration only.

If you did see some of it: stop, change nothing in this repository, and report
what you saw. Never remove a `Claude-Session` line from a commit.
