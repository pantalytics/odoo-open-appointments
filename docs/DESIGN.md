# Open Appointments

Goal: customers book an appointment online on Odoo Community without missing Enterprise's Appointments, and a company can bring its Enterprise data along.

Done when: appointment types with duration, opening hours, people or resources (rooms, tables, with capacity), questions, confirmation by hand or at once, reminders, a link to share, move and cancel by the customer, time zones, no double booking, own calendar respected; every column of the Enterprise app has a place or a written reason.

One module, `pan_appointments`, on Community's `calendar`, `portal` and `resource`. No website module needed; with it installed the pages take over its layout.

## Why not the OCA's resource_booking

We looked at `resource_booking` (OCA/calendar, AGPL-3) first and wrote our own.

- A booking there starts with a colleague, who makes it and sends the customer a link to choose the time. A page where a stranger books does not exist, and that is what this app is for.
- It has no capacity, questions, guests, choice of person before or after the time, fixed times, countries or limits. What we could keep is the calculation of free time, the smallest part.
- Its licence is AGPL-3, ours is LGPL-3: extending it would make the whole app AGPL-3.
- Reading its code, the check for a double booking reads the database without a lock, so two bookings at the same moment look possible. We did not test that.

Its idea to subtract meetings and leaves from the working hours is the same as ours. No code was taken over.

## Decisions

**A booking is a record of its own, next to one meeting.** `pan.appointment.booking` holds the customer, the answers, the state and the token. The meeting (`calendar.event`) is there for the calendar of the person and a linked Google or Outlook calendar. All colleagues can read meetings, so only the name of the customer and the type are on it; address, phone and answers are on the booking. A group is one booking and one meeting per customer, so customers never see each other.

**The database decides who was first.** Every way to book or move ends in `_check_free`: it writes a row per person and resource (`pan.appointment.lock`), so a transaction that waited is refused by PostgreSQL and run again by Odoo with what the other one booked. Then it looks. `test_concurrent.py` does this with real transactions.

**The customer is not in the meeting.** Its attendees are the person, colleagues who come along or were added by hand, nobody from outside. Google and Outlook would invite a customer themselves, for a request too, next to our mail; and they would show every guest to the others. So the customer gets our own calendar file, with the same number after a move so that it replaces the old one, and our own reminder: Odoo sends none for a meeting that is in Google or Outlook.

**The meeting is written as the person.** A linked calendar belongs to somebody, and Odoo's synchronization uses the calendar of who writes. When a booking in a linked calendar goes to another person, the old meeting is deleted there and a new one made, with the same link for the video call.

**A request holds the time.** With confirmation by hand the time is gone for others until somebody refuses.

**The two stay the same.** Moving or deleting the meeting in the calendar moves or cancels the booking and tells the customer. A move from Google or Outlook has happened already: it is taken over without a check. An appointment cannot repeat or last all day. The trash can in the calendar asks for a reason first, as the customer is told.

**Only a button changes something.** Moving and cancelling are POST, as mail programs open every link in a mail. The same form sent twice is one booking.

**A link from before the move keeps working.** `/calendar/view/<token>`, in mails that Enterprise sent, leads to our page of the booking. Community has nothing on that address. It is found by the token of the booking, which Migrate took from the meeting. The token of a meeting made here opens nothing: it is in the link of the video call, which guests have too. Another customer on the booking gets a new token, so the old link stops then.

**A visitor learns nothing.** A type that is not published is a 404 without its link. A known contact is used by address, but its name and phone are neither shown nor changed. A visitor who types a colleague's address does not block that colleague's day. The page never says why a time is not free.

**A visitor does not write our mail.** Anybody can type the address of a stranger. A name with a web address in it is refused, the reason of a customer goes to the colleague only, an address gets at most 10 bookings a day and a booking moves at most 10 times by its link. Many addresses from one place are for reCAPTCHA or Turnstile (Odoo's own settings) and the proxy.

**Mail**: one each for customer and guests, from the company, in the language and time zone they booked in. Guests get no link. Colleagues get theirs the way they chose in their preferences. Nothing is sent about what is over.

**Reminders follow the type, until somebody changes them on the meeting.** Then the booking keeps its own (`own_reminders`, `reminder_ids`), also after a move; put back to what the type has, it follows the type again. What Google or Outlook changes is for one person, not for the customer. Two reminders for the same moment (1 day and 24 hours) are one mail. A customer who is in the meeting gets our text message, not Odoo's as well.

**Rights.** An employee reads the bookings with themselves, or that they are responsible for when there is no person, and confirms or cancels them. *User* handles all bookings, shares links and makes own types with fixed times or any time. *Administrator* sets up and publishes. Every record of a company stays in it. Opening hours follow their type; a question used by another company cannot be changed.

## Choices the goal did not make

| Choice | Why |
|---|---|
| The limit to cancel is for moving too | A customer who may not cancel would move it a year ahead |
| Moving a type confirmed by hand asks again | The time was confirmed, not the customer |
| The person with the fewest bookings that week is next | Fair without settings |
| The smallest resource that fits, else the fewest combined | Keeps the large tables for large groups |
| A resource without working hours is always open | A table is there on Saturday too; the opening hours of the type count |
| Who books by hand may go past the calendar and the opening hours, never past another booking | They are on the phone with the customer. The form says when something else is there |
| Closing a resource cancels nothing | It lists who has to be called |
| A coming booking is cancelled before it can be deleted | Else the customer is never told |
| A shared resource is never too full, also by hand | Else the places that are short are forgotten and sold again. Raise the capacity instead |
| Another customer on a booking is a new appointment for them | Who had it reads that it is cancelled, and their link stops working |
| The address typed on a booking is put on a contact without one | Else somebody who books by phone gets no mail |
| A type cannot take longer than its opening hours | 45 for 45 minutes is 45 hours, and then nothing is ever free |
| Who comes in later hears what it is, not what changed | A new customer, guest, person or a corrected address gets the message of now, once; who goes out reads that it is cancelled. A corrected address gets a new link |
| Moved by the customer and to be confirmed again: the mail of a request | It also takes the old time out of their calendar |
| The address on the contact of somebody with a login is never filled in | A new password goes there |
| A contact of another company cannot be chosen, also by who sees both | The booking copies name and address, and the others here could not open it. Who was in it already stays |
| Only what Odoo's own synchronization writes as superuser counts as Google or Outlook | The context and the id can be sent by anybody |
| Rights are looked at before and after a change | Odoo looks before it only, so a record could be moved out of reach |
| In the calendar only who handles the booking moves or deletes its meeting | Odoo lets every employee change every meeting |
| Delete in the list of the calendar app cancels without asking a reason | The trash can and the form ask; the list is for many at once |
| The right User does not include changing contacts. Without a customer, the name typed on a new appointment is enough | Only a new customer on the phone needed it. The app finds the contact by address or makes it, as it does online, and changes nothing that is known |
| A new guest by hand, a new address for a type and a new customer on an existing appointment do take the right on contacts | Choose a contact that is there, or make a new appointment |
| The update to 19.0.1.1.0 gives who had the right on contacts by way of ours that right by itself | Nobody loses anything by an update. Who gets User later does not get it |
| Who does not handle an appointment cannot change the reminders its customer gets | Odoo lets every employee change every meeting. A message on their own screen they can add |
| Without an address of the company the mail comes from the colleague | Else nothing is sent on the first day. The type warns when there is nobody |
| A changed person is told to both colleagues, and to the customer when customers choose the person | Otherwise nothing they chose changed |
| Who plans by hand is warned, not stopped: busy, closed, too many people, outside the opening hours | A chair can be added and a room opened. Only a place somebody else has is refused |
| Closing goes through Close Resources, also from Configuration | It shows who is booked in that time |
| Paying in advance is `pan_appointments_payment`, which installs itself where `account_payment` is | It needs accounting, and who has that gets it without looking for it. It does nothing until a type asks for a payment |
| Refunds are by hand | Whether money goes back after a cancellation is the company's choice. The office gets an activity |

## Not there

| What | Why |
|---|---|
| A lead in CRM for every booking | The same; the booking has the contact |
| Google Reserve | A contract between Google and Odoo S.A. |
| A timeline without Open Planning | It is `pan_appointments_timeline`, on the Gantt view of Open Planning, and installs itself where that view is. Without it the calendar view shows them |
| Blocks for the website builder | The link works in any button |
| A lock on ordinary meetings | A colleague who plans a meeting in the same second as a customer books gets both; the form shows it |

## Bringing Enterprise data along

Our models have their own names, so both can be read side by side. Migrate creates as superuser with `pan_appointment_import` in the context: nothing is checked, made or sent, and a type gets no default hours, people, questions or reminders. It passes the existing meeting as `event_id` and the token of that meeting as `token`: with that the old link works. A booking to come whose meeting has other reminders than its type keeps them; the app looks at the meeting itself.

At the first change of an imported booking its meeting becomes like ours: our name, location and reminders, and no customer among the attendees. An all-day meeting stays as it is and does not take the booking along. Cancelling an imported booking archives its meeting.

| Enterprise | Here |
|---|---|
| groups `appointment.group_appointment_user`, `group_appointment_manager` | `pan_appointments.group_user`, `group_manager` |
| **appointment.type** `name`, `active`, `sequence`, `is_published`, `image_*`, `country_ids`, `location_id`, `question_ids`, `resource_ids`, `reminder_ids`, `slot_ids`, `start_datetime`, `end_datetime`, `allow_guests`, `hide_duration`, `hide_timezone`, `show_avatars`, `message_intro`, `message_confirmation`, `min_schedule_hours`, `max_schedule_days`, `min_cancellation_hours`, `user_capacity`, `manage_capacity`, `auto_confirm` | the same name |
| `appointment_duration` | `duration` |
| `slot_creation_interval` | `interval` |
| `appointment_tz` | `tz` |
| `staff_user_ids` | `user_ids` |
| `schedule_based_on` | `based_on` |
| `category` | `category`, the same four values |
| `is_auto_assign`, `is_date_first` | `assign`: `auto`; else `time_first` or `who_first` |
| `event_videocall_source` | `videocall`; `discuss` only. A Google Meet link comes from Odoo's Google calendar |
| `manual_confirmation_percentage` | `manual_above` |
| `max_bookings` | `customer_limit`. The public documentation does not say what it limits: check before mapping |
| `appointment_invite_ids` | `invite_ids` |
| `meeting_ids` | `booking_ids`, each with its meeting |
| `booked_mail_template_id`, `canceled_mail_template_id` | `booked_template_id`, `cancelled_template_id`. Templates are on another model, so the text is not taken over by itself |
| `activity_ids`, `message_ids`, `message_follower_ids` | the same; a follower who is a colleague is told about bookings |
| `website_message_ids` | none: there is no public chatter on a type |
| `rating_ids` | none: nothing asks for a rating |
| **appointment.slot** `allday`, `start_hour`, `end_hour`, `start_datetime`, `end_datetime`, `weekday`, `slot_type`, `appointment_type_id` | the same; `type_id` |
| `restrict_to_user_ids`, `restrict_to_resource_ids` | `user_ids`, `resource_ids` |
| **appointment.question** `name`, `active`, `sequence`, `placeholder`, `question_type`, `question_required`, `extra_comment`, `is_default`, `is_reusable`, `answer_ids` | the same |
| `appointment_type_ids`, `answer_input_ids` | `type_ids`, `input_ids` |
| **appointment.answer** `name`, `question_id`, `sequence` | the same |
| **appointment.answer.input** `question_id`, `value_answer_id`, `partner_id` | the same; the partner is that of the booking |
| `value_text_box`, `calendar_event_id`, `appointment_type_id` | `value_text`, `booking_id`, `type_id` |
| **appointment.resource** `name`, `active`, `sequence`, `description`, `capacity`, `shareable`, `company_id`, `resource_id`, `resource_calendar_id`, `image_*` | the same |
| `appointment_type_ids`, `destination_resource_ids`, `source_resource_ids` | `type_ids`, `linked_resource_ids`, `linked_from_ids` |
| **appointment.booking.line** `capacity_reserved`, `capacity_used` | the same |
| `appointment_resource_id`, `appointment_type_id`, `calendar_event_id`, `event_start`, `event_stop` | `resource_id`, `type_id`, `booking_id`, `start`, `stop` |
| **appointment.invite** `short_code`, `access_token`, `appointment_type_ids`, `staff_user_ids`, `resource_ids`, `calendar_event_ids` | `short_code`, `token`, `type_ids`, `user_ids`, `resource_ids`, `booking_ids`. `/book/<short_code>` is the same address, so links that were shared keep working |
| `resources_choice` | `choice`: `all_assigned_resources` is `all`; `specific_resources` and `current_user` are `some`, the last with that user |
| `appointment_type_count`, `identical_config_id` | none: computed, and sharing the same types again gives the same link |
| **appointment.manage.leaves** | `pan.appointment.close`, a wizard: nothing to take over. What was closed is in `resource.calendar.leaves` |
| **calendar.event** `appointment_type_id`, `appointment_status`, `appointment_booker_id`, `appointment_invite_id`, `appointment_resource_ids`, `appointment_answer_input_ids`, `booking_line_ids`, `access_token` | on the booking: `type_id`, `state`, `partner_id`, `invite_id`, `resource_ids`, `answer_ids`, `line_ids`, `token` |
| `calendar.event` `alarm_ids` | stay on the meeting, and are `reminder_ids` of the booking when the type has others |
| `calendar.event` `name`, `partner_ids`, `user_id` | stay on the meeting; the first partner who is not the person is the customer, the others are `guest_ids` |
| `calendar.alarm` `default_for_new_appointment_type` | `pan_default_reminder` |
