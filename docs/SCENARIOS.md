# Scenarios

What a customer and a small company do with this app, and what goes wrong. One line is one expectation somebody can check. `must`: a user leaves over it. How each was run:

- `todo`: not run yet
- `unit`: an Odoo test; `http`: an Odoo test over HTTP
- `both`: an Odoo test with transactions at the same moment
- `E01`: the check with that number in tools/e2e/run.cjs, in a browser; E41 and up are in tools/e2e/crm.cjs, `T01` and on in tools/e2e/timeline.cjs
- `js`: a JavaScript test of `pan_appointments_timeline`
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
| B21 | Stranger | Gives a visitor a form of ours with a key of their own, by a link or from another website | The key is not used: it does not open what the visitor books | must | http |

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

## On the timeline

With `pan_appointments_timeline` and the Gantt view of Open Planning.

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| T01 | Reception | Opens Timeline, People or Resources | Everybody and every table, also without a booking, with hours used of the hours open; closed time is grey | must | T01, unit |
| T02 | Reception | Drags to another time and table | Moved, the customer gets one mail, the meeting moves along | must | T02, unit |
| T03 | Reception | Drags to a time or table that is taken | The reason, and the booking is back where it was, no mail | must | T03, unit |
| T04 | Reception | Makes a visit longer, or drops six people on a table for two | Saved, and told there is room for two, as in the form | | T04, js |
| T05 | Restaurant | Drags one of two combined tables to a third | That one is swapped, the other stays; to the other one of the two only the time changes | must | T05, unit, js |
| T06 | Reception | Draws on an empty spot | The form with who, what, when and the type when there is one | must | T06, unit, js |
| T07 | Manager | Draws on an empty table and closes it | The wizard with table and time; grey after that, without the reason | must | T07, unit |
| T08 | Reception | Drags what a colleague moved or cancelled a moment ago | Refused, and the screen shows how it is now | must | T08, unit |
| T09 | Reception | Drags to another person, confirms a request from the form | Both get their mail; the color changes | must | T09, unit |
| T10 | Reception | Looks at the status | To confirm, booked, attended, no show and cancelled each have a color, also in words; what is over cannot be dragged | | T10, js |
| T11 | Reception | Drags in a week or a month | The day changes, the hour stays | must | T11 |
| T12 | Employee | Opens the timeline | Only their own, and nothing can be dragged, also not by RPC | must | T12, unit |
| T13 | Reception | Uses a phone | Fits at 390 wide, a tap makes an appointment | | T13 |
| T14 | Company | Has a second company | Only its own people and tables | must | unit |
| T15 | Employee | Is ill | Grey with "Time Off", never why | must | unit |
| T16 | Company | Has 50 tables and 2000 bookings in a month | Loaded in under 2 seconds on the server | must | unit |
| T17 | Company | Opens the day the clock changes | Opening hours are the hours on the wall | | unit |
| T18 | Reception | Books by hand where a colleague already is elsewhere | Light grey "Busy" in the calendar of that person, without what it is | | unit |
| T19 | Company | Archives a table that still has bookings | The bookings keep a row with its name | | unit |
| T20 | Company | Uninstalls the timeline | Bookings stay, the rest of the app works | must | hand |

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

## Customers, opportunities and numbers

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| C01 | Customer | Books a type that makes opportunities | One, with the contact, the answers in the notes and the salesperson | must | E41, http, unit |
| C02 | Customer | Presses Book twice | One opportunity | must | http |
| C03 | Two colleagues | Confirm the same request at the same moment | One opportunity | must | both |
| C04 | Customer | Sends a request that is refused | No opportunity | must | unit |
| C05 | Customer | Moves and cancels | Told in the opportunity, with the reason | must | http, unit |
| C06 | Salesperson | Deletes the opportunity, and the booking goes on | No second one | must | unit |
| C07 | Salesperson | Merges two opportunities | The appointments and the links go along | must | unit |
| C08 | Known customer | Types another name and phone | In the notes, the contact stays as it was | must | http, unit |
| C09 | Somebody new | Books twice at the same moment | One contact | must | both |
| C10 | Customer | Has a salesperson, who is free | Gets that one, and reads nothing about it before | must | http, unit |
| C11 | Customer | Has a salesperson, who is busy or not in the type | Gets another | must | unit |
| C12 | Two customers | Of one salesperson, take the same time at the same moment | One gets the salesperson, one a colleague | must | both |
| C13 | Salesperson | Shares a type from an opportunity | What is booked belongs to it, nothing new is made | must | E42, http, unit |
| C14 | Salesperson | Shares a few chosen times | Only those, also on a Saturday; a taken one is refused | must | E43, unit |
| C15 | Visitor | Opens that link | Nothing of the opportunity on the page | must | E42, http |
| C16 | User without CRM | Shares the same type | The link of everybody, not the one of the opportunity | must | unit |
| C17 | User | Points a link or a booking to an opportunity that is not theirs | Refused | must | unit |
| C18 | Recruiter | Shares times with an applicant | The booking belongs to the applicant, and is no opportunity | | E45, unit |
| C19 | Administrator | Opens Reporting | Appointments, hours, people, no shows, cancelled and days ahead, by type, person, resource, day and month | must | E44, unit |
| C20 | Employee | Opens Reporting | Only their own | must | unit |
| C21 | Administrator | Looks at the answers | How often each choice was given | | E44, unit |
| C22 | Contact who gets a copy | A customer books, moves or cancels | One mail each time, without the link and without other customers | must | E41, unit |
| C23 | Migrate | Brings in bookings with their opportunity | Linked, nothing new made and nothing said | must | unit |
| C24 | Administrator | Updates from 19.0.1.1.0 | No booking changes, no mail | must | update |
| C25 | Administrator | Uninstalls the part for CRM, then the app | The opportunities stay, linked to their meetings | must | hand |

## Paying first

With `pan_appointments_payment`. `P01` in How is the check with that number in tools/e2e/pay.cjs, with Odoo's demo provider.

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| P01 | Customer | Books a type with a price | Price with tax from the first page, pays, booked, invoice paid, one mail "Booked" and one "Paid", at 1440 and 390 wide | must | P01, http, unit |
| P02 | Administrator | Sets a price, and opens a paid booking | Price, invoice and payments on it | must | P02 |
| P03 | Customer | Fills in the form and does not pay | Not booked, no mail, no meeting; the time is free again after 15 minutes | must | unit |
| P04 | Customer | Closes the browser right after paying | Booked all the same | must | P04, unit |
| P05 | Customer | Has a payment that fails | Told, and can try again; the time stays theirs | must | P05, http, unit |
| P06 | Customer | Pays by transfer | The time is kept 3 days; booked when the money is in, or cancelled and told | must | P06, unit |
| P07 | Customer | Pays in two tabs | Booked once; told they get one back, the office gets an activity | must | P07, both |
| P08 | Customer | Pays too late, the time is still free | Booked | must | unit |
| P09 | Customer | Pays too late, somebody else has the time | Not booked, told they get it back, the office gets an activity | must | http, unit, both |
| P10 | Two customers | Want to pay for the same time at the same moment | One gets to pay, the other is told | must | both |
| P11 | Customer | Wants another time while paying | The first one is free at once | | P11, http |
| P12 | Customer | Cancels what is paid | Told who to ask about a refund; the office gets an activity | must | P12, unit |
| P13 | Customer | Moves what is paid | No second payment | must | unit |
| P14 | Provider | Tells us twice, or in another order | One invoice, one booking | must | unit |
| P15 | Accountant | Looks at the invoice | Tax and total to the cent as shown to the customer, also for another fiscal position or price per person | must | unit |
| P16 | Company | Has books that refuse the invoice or the payment | The booking stands, the office gets an activity with the reason | must | unit |
| P17 | Receptionist | Books by hand | No payment | must | unit |
| P18 | Receptionist | Gets the money another way, or lets somebody come without paying | One button on the booking | | unit |
| P19 | User | Writes a price, a payment or "paid" over RPC | Refused | must | unit |
| P20 | Customer | Fills in the address of somebody else | Sees no cards, address or invoice of theirs | must | http |
| P21 | Two companies | Each have their own type with a price | Each its own provider, currency and invoice | must | unit |
| P22 | Administrator | Uninstalls with paid and unpaid bookings | Paid ones stay booked, unpaid ones are cancelled, invoices and payments stay | must | hand |
| P23 | Company | Uses website_payment next to it | Both work | must | hand |
| P24 | Dutch customer | Pays | Dutch pages and mails | must | hand, http, unit |
| P25 | Company | Installs it on a database with bookings of the version before | No booking changes, no type asks for a payment | must | update |
| P26 | Company | Uses a real provider, or Odoo's Wire Transfer | As above | must | todo |
| P27 | Company | Refunds through the provider | Automatic when a customer cancels | | ✗ by hand, from the payment: whether money goes back is the company's choice |
| P28 | Customer | Pays by transfer for an appointment in a few hours | The time is kept until the start and not longer; until when is on the page and in the mail | must | P06, http, unit |
| P29 | Customer | Has a transfer that comes in after the start | Not booked, told they get it back, the office gets an activity. Paid before the start and handled after it is booked | must | unit |
| P30 | Customer | Leaves the payment page and takes another time, with a limit on open bookings | The first one is given up. With a payment on its way they see that one, and can choose there. In a frame on another website the browser keeps nothing: they wait until the time to pay is over | must | P30, http |
| P31 | Company | Captures payments by hand, whole or in parts, in any order | Booked and the invoice paid; no button Payment Received for it, that is for a transfer | must | P31, unit |
| P32 | Customer | Is booked while the books refused the invoice | Not told they get money back; a second payment is one too many, cancelling gives the activity | must | unit |
| P33 | Colleague | Cancels what is paid in the calendar, or another program does | The office gets the same activity, once | must | unit |
| P34 | Colleague | Moves an appointment that is not paid yet onto a taken time, or to somebody who is busy | Refused | must | unit |
| P35 | Customer | Waits on a transfer, and the office moves it or corrects the address | Told the new time, or gets the new link with how to pay | must | unit |
| P36 | Accountant | Looks at the salesperson on the invoice | Who the appointment is with, else who is responsible for the type, else nobody | | unit |
| P37 | Administrator | Closes a room that somebody is paying for | In the list of who had booked | | unit |
| P38 | Accountant | Gets a transfer after the booking was cancelled, or after the customer paid in another way or chose another time | Payment Received is there as long as the transfer is open; booked when the time is still theirs, else an activity to give it back | must | P38, unit |
| P39 | Receptionist | Opens a cancelled appointment again, with money that came in too late | Paid with that money: one invoice, no activity to give it back, the page promises nothing. What went back does not count. Cancelled again gives an activity again | must | P38, unit |
| P40 | Company | Has a payment that is reserved and not captured | An activity to capture it. The time is kept until the start, no job cancels it and the customer is not told it did not come in. Cancelled, or paid in another way: an activity to void it | must | P31, unit |
| P41 | Administrator | Uninstalls with payments that are done, on their way or reserved | What is done is booked with its invoice; an activity on the customer for the others, which stays; types with a price are off the page and out of the shared links | must | hand, unit |
| P42 | Receptionist | Changes the number of people, with a price per person | Before a payment the price follows, and a page that was open asks to reload. With a payment on its way or in: refused | must | http, unit |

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
| S15 | Customer | Books a type with a price in a frame | Pays in a window of its own; back in the frame it says how it went | must | `pay.cjs`, http |
| S16 | Visitor | Types the address of a type of another company on this website | Not found, as it is not in the list; a shared link works | must | http |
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
