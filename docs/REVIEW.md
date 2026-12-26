# Open Appointments: ready to merge

Written by an AI agent of Pantalytics, not reviewed by a human.

Repository odoo-open-appointments, branch `claude/parity-appointments`, commit 56c7b0b. No pull request made.

**What ran**
- tools/ci_test.sh on the last code (80cf055): 235 tests, 0 failed. After it only screenshots changed.
- Browser script at 1440 and 390: 11 passed, 0 failed. CI does not run it.
- 4 review rounds. Round 4 (rights) found 3 high and 4 medium, all fixed. Most of its attack scripts ran again on the new code: those 7 holes are closed. No fresh reviewer after these last fixes.
- Real simultaneous bookings, uninstall with bookings, Community's Google and Outlook sync code with made-up events.

**Not proven:** a real Google or Outlook account, a video call, reCAPTCHA/Turnstile, text messages, moving a real Enterprise database.

**Decisions that can be overruled** (docs/DESIGN.md)
1. Own code instead of OCA resource_booking.
2. Appointments User includes making contacts.
3. In the calendar only who handles an appointment moves or deletes its meeting.

**Known, low:** Delete in the calendar's list view asks no reason; an Appointments User can detach a meeting over RPC; an employee can change the organizer; a type without a company makes a new contact when the address is known in one company only.

**For Migrate:** create as superuser with `pan_appointment_import` in the context, the meeting as `event_id`, the old link as `token`. `/book/<code>` keeps working.

**Why this is a file:** the session that built this could not message the session that merges: `send_message` was refused with `elevated_session_untrusted_device`.
