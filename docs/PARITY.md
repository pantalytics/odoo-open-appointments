# Next to Odoo Enterprise

Written by Rutger's AI agent (Pantalytics), not reviewed by a human.

What the public documentation, the feature page and the release notes of Odoo 19 say Appointments does, and where this app stands. From those
public pages only. `there`, `partly`, `missing`, `not doing`. Every `there` has its proof in [SCENARIOS.md](SCENARIOS.md).

| Feature | State | Here |
|---|---|---|
| Book online by free time of people | there | |
| Resources with a capacity, linked resources, combined and shared | there | |
| At most 12 people on the page unless a parameter says more | there | No limit but the capacity |
| Pick who then when, when then who, or assigned | there | |
| Pre-booking time, days ahead, a date range, a limit to cancel | there | |
| Weekly hours, fixed times, personal links with chosen times | there | |
| Group sessions: more bookings on one time | there | |
| Pictures, time zone, place, online meeting | there | |
| Confirm by hand | there | |
| Reminders by mail or text message | there | |
| Guests, questions (reusable, default, required), messages | there | |
| Move and cancel by the customer | there | |
| Close a resource | there | |
| Warned when booking who or what is unavailable | there | |
| Google and Outlook calendars, Google Meet | there | By Odoo's own synchronization |
| An opportunity in CRM for every booking, with the answers | there | `pan_appointments_crm` |
| The salesperson of a known customer gets the booking | there | `pan_appointments_crm`, a choice on the type |
| Share times from a lead or an applicant | there | `pan_appointments_crm` and `pan_appointments_hr_recruitment` |
| Payment before the booking is confirmed | there | `pan_appointments_payment`, on Odoo's payment providers. Proven with the demo provider only |
| A timeline of people and resources | there | `pan_appointments_timeline`, on the Gantt view of Open Planning |
| Report on bookings and on answers | there | |
| Contacts who hear of every booking (carbon copy) | there | Copy To on the type |
| Visible on one of several websites, a menu item, a building block | there | `pan_appointments_website`, installs itself with Website |
| Embedded on another website | there | A frame, for the websites a link names |
| Google Reserve | not doing | Only partners of Google can connect to it |

## Decisions

| About | Choice, and why |
|---|---|
| When there is an opportunity | When the booking is booked or confirmed. A request that is refused makes none, and one somebody deleted is not made again |
| A known contact | Never changed by what a visitor types: another name or phone goes in the notes |
| Own Salesperson First | Does not change which times are offered, so a visitor learns nothing from it |
| An applicant | Gets no opportunity |
| Chosen times on a share | Ignore working hours, as a colleague chose them; time off and other bookings count |
| A copy | One mail per contact per event, not to who hears of it already, without the link to cancel |
| Hours in the report | Without what was cancelled. An employee sees only their own |
| The timeline | Two menus, people and resources: how full a row is means something else. Dragging never cancels, and never mails for a copy |
| Not paid yet | The time is held 15 minutes, 3 days for a transfer. It ends by its time, not by a job |
| Paid too late | Booked when still free. If not, the customer is told they get it back and the office gets an activity |
| After the start | A payment that comes in after the start is too late, also when the time was free: nobody can come any more. What counts is when it was paid, not when Odoo handled it |
| A transfer for an appointment soon | Still offered, as Odoo does not say how fast a way to pay is. The time is kept until the start, and the customer reads until when. A company that wants none sets the pre-booking time |
| What is paid | Decided by the payment, not by the invoice: a closed month does not make it unpaid |
| Payment by card that the company captures | Booked once captured, on the payment itself. Payment Received is for transfers. Until then the office has an activity, and no job cancels it: the money is reserved, so the company decides. The time is kept until the start |
| Paid too late, and opened again | Paid with the money that came in, unless Odoo knows it went back. A refund outside Odoo it does not know: register that one on the payment first |
| The number of people, with a price per person | The price follows until there is a payment, at the price per person of the booking. After that it is refused: the invoice is made. A payment that was started before and comes in after counts for what it is, and too much gives an activity |
| Uninstalling payments | Types with a price go off the page and out of the links, as they would be free. What is on its way or reserved becomes an activity on the customer, as the appointments may go too |
| Left the payment page | With a limit on open bookings, another time in the same browser takes the place of the first one, unless a payment was started |
| Salesperson on the invoice | The person of the appointment, else the responsible of the type, else nobody |
| A type of another company | Has a page on the websites of its own company only. A shared link opens it everywhere |
| Refunds | By hand: whether money goes back is the company's choice |
| The price | Sales price of the product in the currency of the company. No pricelists |
| Who may show the frame | Set per link, nobody at first. In a frame everybody is a visitor, so another website cannot book in the name of who is signed in |
| Paying, moving and cancelling from a frame | In a window of its own: banks do not let their pages be framed |
| A block without types that are left | Goes away. It never falls back to all types |

## Bringing data in from Enterprise

For who writes the import. As superuser with `pan_appointment_import=True` in the context: no mail, no activity,
no check of what is free. The types first, then the bookings.

| What | Fill in |
|---|---|
| A type on the website | `website_id`, `is_published`, `website_meta_title`, `website_meta_description`, `website_meta_keywords`, `website_meta_og_img`, `seo_name`: the same names. Install `pan_appointments_website` before |
| A shared link | `embed_sites`: empty, so nobody may frame it until the company says who |
| A type with a price | `has_payment`, `product_id`, `price_per` |
| A paid booking | State `booked`, `is_paid`, `invoice_id`, `product_id`, `quantity` (the places when it is per person), `price_unit`, `tax_ids`, `currency_id`, `amount_total`, `amount_tax` |
| Its payment | `pan_booking_id`, and `is_post_processed`, or Odoo handles it once more |
| A booking that waits for its payment | `pay_until` |
| A lead or an applicant | `opportunity_id`, `applicant_id` stay on the meeting; the booking takes them from its `event_id`. On the type `create_opportunity` |

- Payments that are reserved and not captured get no activity by the import: look at those by hand.
- Blocks on website pages are not brought over.
- Name the modules that install by themselves in the list to install: `-u` on a database that is there does not
  add them.
- Not run with the data of a real Enterprise database.
