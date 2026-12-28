# Open Appointments for Odoo Community

Customers book a time online, on Odoo 19 Community: with a person, or for a room or a table. They get one mail with a
link to move or cancel, and the appointment is in the calendar of who it is with.

![A customer chooses a time](docs/screens/time-1440.png)

**In development.** Nothing here is released yet. What the app has to do is in [docs/DESIGN.md](docs/DESIGN.md). What
was tried, and what came out, is in [docs/SCENARIOS.md](docs/SCENARIOS.md): a line that says `todo` or `✗` there is not
proven, so do not count on it.

## What it does

- **Appointment types** with a duration, opening hours, a place, a picture and questions. Every week, in a period, or at
  times you choose one by one.
- **People or resources**: the customer picks somebody, or gets who has the fewest that week. Rooms and tables have a
  capacity, can be shared, and can be combined for a large group.
- **Never twice**: meetings, time off and working hours count, and of two customers at the same moment one gets the time.
- **Confirm by hand** or at once. A request holds the time.
- **Customers** see times on their own clock, bring guests, answer questions, move and cancel by the link in their mail.
- **Links** to share one type, a few, or one colleague. A type that is not published can only be found that way.
- **Copies**: contacts who get an email about every booking, move and cancellation of a type.
- **Reporting** on appointments and on the answers customers gave. An employee sees only their own.
- **With CRM** (`pan_appointments_crm`): a booking makes an opportunity, a customer gets the salesperson they have, and
  Share Times on an opportunity gives a link for that customer.
- **With Recruitment** (`pan_appointments_hr_recruitment`): Share Times on an applicant.
- **On a timeline** of people and of rooms or tables, when Open Gantt View from
  [Open Planning](https://github.com/pantalytics/odoo-open-planning) is installed: how full a day is, and drag an
  appointment to another time, person or table. The customer gets the same mail as after a change in the form.
- **Up-front payment** with `pan_appointments_payment`, on Odoo's own payment providers. The price is a service product,
  the time is held while the customer pays, and the invoice is made once it is paid. It installs itself where Odoo's
  invoicing and online payments are, and does nothing until a type asks for it. Refunds are by hand.
- **On another website**: a link has a piece of HTML that shows the booking pages in a frame there. Only the websites you
  fill in can show it. It works without cookies.
- **On your website**: with Odoo's Website installed, Open Appointments on the Website comes along. A type is on all your
  websites or on one, there is a switch to publish on its page, a menu item, and a block for the website builder.
- **Reminders** by email. **Dutch** is included.

## Installing

You need Odoo 19 Community, nothing from outside Odoo. Website is not needed; when it is installed the pages take over its
layout.

1. Get this repository on the server, branch `19.0` once there is a release, `main` until then.
2. Put its folder on `addons_path`, next to Odoo's own.
3. Restart Odoo, choose Update Apps List, and install Open Appointments.
   The parts for CRM, Recruitment, Website and payments come along when those apps are there. When both were there before
   an update brought the part, install it by hand in Apps.
4. Give who handles appointments the right User, and who sets it up Administrator. Employees need nothing: they see
   their own appointments.
5. Make a type and publish it. It is on `/appointments`.

For the timeline, put the folder of Open Planning on `addons_path` as well and install Open Gantt View. Open Appointments:
Timeline then installs itself. Without it everything else works.

Anybody on the internet can fill in the form, and it sends mail. Switch on reCAPTCHA or Cloudflare Turnstile in Odoo's
settings and limit the number of requests in your proxy. Try it first on a copy of your database that cannot send mail.

## Licence

LGPL-3.0 or later, by Pantalytics B.V. Not affiliated with Odoo S.A.
