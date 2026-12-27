# Scenarios

What a customer and a small company do with this app, and what goes wrong. One line is one expectation somebody can check. `must`: a user leaves over it. How each was run:

- `todo`: not run yet
- `unit`: an Odoo test; `http`: an Odoo test over HTTP
- `both`: an Odoo test with transactions at the same moment
- `E01`: the check with that number in tools/e2e/run.cjs, in a browser
- `hand`: run once on a lab database, not kept as a script
- `update`: run once, from the version before to this one
- `✗`: does not do what is expected, with the reason

## Booking

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| B01 | Customer | Opens /appointments | The published types, with how long and where | must | E01, http |
| B02 | Customer | Opens a type | The month with the first free time, that day chosen | must | E01 |
| B03 | Customer | Chooses a time, fills in name and email | Booked, one mail with a file for the calendar | must | E01, http, unit |
| B04 | Customer | Is in another country | Sees times on their own clock and can change it | must | E02 |
| B05 | Customer | Books over the clock change in March | The same hour on the wall; an hour that is not there is not offered | must | unit |
| B06 | Customer | Chooses the person, before or after the time | Only who is free then | must | E01, unit |
| B07 | Customer | Has no preference | Gets who has the fewest that week | | unit |
| B08 | Customer | Books a table for 5 | The smallest table for 5, or two that are linked | must | E03, unit |
| B09 | Customer | Leaves a field empty or types nonsense | Told which one, nothing lost | must | http |
| B10 | Customer | Presses Book twice | One booking | must | http |
| B11 | Customer | Chooses a time somebody just took | Told, with other times that day, nothing lost | must | http |
| B12 | Customer | Answers questions | On the booking, not in the calendar all colleagues read | must | http, unit |
| B13 | Customer | Brings guests | Each their own mail, without the link to cancel | | http, unit |
| B14 | Customer | Has reached the limit of open bookings | Told so | | http |
| B15 | Customer | Works on a phone | Everything fits at 390 wide | must | E01 |
| B16 | Customer | Uses only the keyboard | Can book | | E04 |
| B17 | Customer | Goes back to change the time after filling in the form | What was typed is still there | | E07 |
| B18 | Customer | Presses Back after booking | Their appointment, not "no longer free" | | http |
| B19 | Restaurant | Has 30 linked tables, and somebody asks for 30 people | A month in under 2 seconds | must | unit |
| B20 | Customer | Sends the same form three times at the same moment | One booking, and that is what they see | must | hand |

## Moving and cancelling

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| M01 | Customer | Opens the link in the mail and moves | New time, the same person if free, one mail | must | E02, http, unit |
| M02 | Customer | Cancels with a reason | The colleague reads it, the time is free again | must | E02, http, unit |
| M03 | Mail program | Opens every link in the mail | Nothing changes | must | http |
| M04 | Customer | Is too late | Told who to contact | must | http |
| M05 | Customer with a login | Opens My Account | Own appointments only | | http |
| M06 | Colleague | Drags the meeting in the calendar | The booking moves, the customer is told | must | unit |
| M07 | Colleague | Deletes the meeting | The booking is cancelled, the customer is told | must | unit |
| M08 | Google or Outlook | Moves the meeting | Taken over. Not tried with a real Google or Outlook account | | unit |
| M09 | Colleague | Presses the trash can in the calendar, or Delete on its form | Asked for a reason first | must | E09, unit |
| M10 | Colleague | Gives the appointment to another customer | Cancelled for the one, new for the other; the old link stops | must | unit |
| M11 | Customer | Has a reminder set, and the person a linked calendar | One reminder. By text message: not tried | must | unit |
| M12 | Colleague | Changes customer, person, guests and time in one go | Everybody hears once, what is true for them | must | unit |
| M13 | Colleague | Corrects the email address | The mail goes there, the old link stops | must | unit |
| M14 | Customer | Moves an appointment that needs confirming | Told that it waits, the old time leaves their calendar | must | unit |
| M15 | Colleague | Drags an appointment to a taken time, in either calendar | Refused with the reason, and it goes back | must | E10 |
| M16 | Customer | Chose the person, and gets another | Told | must | unit |
| M17 | Customer | Opens the link in a mail from before the move from Enterprise | Our page: move and cancel work, at 390 and 1440 wide, in English and Dutch | must | hand, http |
| M18 | Mail program | Opens that link, twice | Nothing changes | must | http |
| M19 | Stranger | Tries a wrong link, or the token of a meeting that is no old link | Not found, always the same | must | http |
| M20 | Customer | Is replaced by another, and opens the old link | Not found | must | http |
| M21 | Colleague | Sets other reminders on one meeting | The customer gets those, also after a move | must | unit |
| M22 | Customer | Has reminders of 1 day and of 24 hours, or an appointment with themselves | One reminder | must | unit |
| M23 | Colleague | Changes reminders in Google or Outlook, or on a meeting that is not theirs | The customer gets what was set here. Not tried with a real Google or Outlook account | | unit |
| M24 | Customer | Came from Enterprise with other reminders than the type | Gets those | must | unit |

## Never twice

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| N01 | Three customers | Book the same time at the same moment | One gets it | must | both |
| N02 | Two customers | The same, with two people free | Each their own | must | both |
| N03 | Two customers | Book the same person through two types | One gets it | must | both |
| N04 | Two groups | Share a room that is too small for both | One gets it | must | both |
| N05 | Customer | Moves while another books | One gets it | must | both |
| N06 | Person | Has a meeting, a day off, or does not work | Not offered | must | unit |
| N07 | Colleague | Books over another booking by hand | Refused, with the reason | must | E08, unit |
| N08 | Colleague | Puts more people in a shared room than fit | Refused | must | unit |
| N09 | Colleague | Plans too many people, in a closed room or outside the opening hours | Warned, not stopped | must | unit |

## Running it

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| R01 | Administrator | Makes a type and publishes it | On the page | must | E05, unit |
| R02 | User | Shares a type | A link to copy; the same one the next time | must | E05, unit |
| R03 | User | Shares with one colleague only | Nobody else can be booked with it | must | http, unit |
| R04 | Colleague | Confirms a request | The customer gets one mail | must | unit |
| R05 | Employee | Opens the app | Own appointments only | must | unit |
| R06 | Administrator | Closes a table for a week | Not offered; sees who had booked | | unit |
| R07 | Company B | Opens the app | Nothing of company A | must | unit |
| R08 | Administrator | Uninstalls with bookings still to come | Gone, the meetings stay | must | hand |
| R09 | Dutch company | Uses all of it in Dutch | No English left | must | unit |
| R10 | Migrate | Brings in Enterprise bookings | No check, no mail, the old links work | must | unit |
| R11 | Administrator | Makes and renames a table | Works without HR rights | must | E08, unit |
| R12 | Receptionist | Books somebody by phone who is new, without a right on contacts | The contact is made, the customer gets the mail | must | hand, unit |
| R13 | Administrator | Types 45 as duration | Told that it is longer than the opening hours | | unit |
| R14 | Company | Has Website installed, in two languages | The pages work in both, in its layout | must | hand |
| R15 | Company | Uses reCAPTCHA or Turnstile | A robot is refused, a customer who tries again keeps what they typed. The answer of Google is a stand-in; Turnstile goes through the same call and was not run by itself | must | http, `website.cjs` |
| R16 | Company | Offers a video call | A link on the page and in the mail that opens the call without signing in, the same after moving | must | http |
| R17 | Administrator | Sends more along with a room than a room | Nothing is written that they may not write | must | hand, unit |
| R18 | User | Points a booking to a meeting, a contact or an email template that is not theirs | Refused | must | unit |
| R19 | Employee | Moves, archives or deletes the meeting of a customer of somebody else | Refused | must | unit |
| R20 | Receptionist | Moves a booking whose contact went to another company | Works | must | unit |
| R21 | Administrator | Duplicates a table without HR rights | Works | must | unit |
| R22 | Company | Has no email address yet | The mail comes from the colleague | must | unit |
| R23 | Employee | Follows a type | Hears only of bookings they may read | must | unit |
| R24 | Appointments User | Moves a type, hours, choice or booking to another company or to what is not theirs | Refused | must | unit |
| R25 | Appointments User | Puts a contact, colleague or room they cannot see on a page, or a link to a hidden type | Refused | must | unit |
| R26 | Branch | Books a contact of the company above it | Works | must | unit |
| R27 | Customer | Books a type without a company with an address that another company knows | Works, and no name is shown | must | unit |
| R28 | Receptionist | Books somebody whose address is known | That contact, unchanged | must | unit |
| R29 | Administrator | Gives somebody User or Administrator | They cannot change contacts by it | must | unit |
| R30 | Company | Updates from 19.0.1.0.0 | Who could change contacts still can, given by hand or not; no booking changes, no mail | must | update, unit |

## On the website, and on other websites

`embed.cjs`, `website.cjs` and `hasty.cjs` are scripts in `tools/e2e`, in a browser at 1440 and 390 wide.

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| S01 | Customer | Books in a frame on another website | Works, also when the browser blocks everything of third parties, and the frame grows along | must | `embed.cjs` |
| S02 | Customer | Goes back in the frame after booking | Their own appointment | | `embed.cjs` |
| S03 | Another website | Frames a page, a link without sites, or a link of other sites | The browser refuses it | must | `embed.cjs`, http |
| S04 | User | Fills in where the link may be shown and copies the HTML | A frame that works | must | `embed.cjs`, unit |
| S05 | Colleague | Is signed in and looks at a frame of ours elsewhere | A visitor like everybody, no button that works for them | must | http |
| S06 | Company | Has two websites and puts a type on one | On that page, in that menu and site map only; its link works everywhere | must | http |
| S07 | Search engine | Reads the site map | Published types of that website, with a title and description. No links, no bookings | must | http |
| S08 | Administrator | Deletes the menu item and updates | It stays away | | update |
| S09 | Company | Uninstalls the website part | The menu item goes, types, bookings and pages stay | must | update |
| S10 | Administrator | Uses the switch on the page of a type | Published, or not there for visitors | must | `website.cjs`, http |
| S11 | Administrator | Puts the block in a page and chooses types and a layout | It shows them; the page keeps numbers only, no names | must | `website.cjs`, http |
| S12 | Customer | Books from the block | Works | must | `website.cjs` |
| S13 | Administrator | Unpublishes or deletes a type that is in a block | It leaves the block. With none left there is no block, never all types | must | `website.cjs`, http |
| S14 | Company | Updates from 19.0.1.1.0 with types, links and bookings | All of it is still there and works | must | update |
| S20 | Customer in a hurry | Presses Book three times | One appointment | must | `hasty.cjs` |
| S21 | Customer in a hurry | Types nonsense | Told at the field, the rest stays | must | `hasty.cjs` |
| S22 | Two customers at one screen | Have the same time open in two tabs | One gets it, the other chooses another time without typing again | must | `hasty.cjs`, http |
| S23 | Customer in a hurry | Goes back, forward and reloads after booking | The appointment, once | must | `hasty.cjs` |
| S24 | Customer in a hurry | Opens the form again while the first is on its way, and books again | The appointment, once, and not "not free any more" | must | `hasty.cjs`, http |
| S25 | Customer in a hurry | Moves in two tabs, and presses twice | The last one counts, one mail for each move | must | `hasty.cjs` |
| S26 | Customer in a hurry | Cancels twice, and moves it in an old tab | Cancelled, one mail | must | `hasty.cjs` |
| S27 | Customer in a hurry | Taps through the months while the connection drops | The last one shows, and Try again | | `hasty.cjs` |
| S28 | Customer in a hurry | Changes the time zone and the time from the form | The day and the zone they had, and what they typed | | `hasty.cjs` |
| S29 | Somebody | Changes the address of the page | A page, never an error | must | `hasty.cjs` |
