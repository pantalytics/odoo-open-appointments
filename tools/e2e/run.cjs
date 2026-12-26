// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// A customer who books, moves and cancels, and the company that sets it up, with a mouse and on a phone. Uses the demo
// data and makes bookings (names end in RUN), so run it on a database for testing. The numbers are the ones in docs/SCENARIOS.md.
//   BASE=http://127.0.0.1:8069 DB=appointments node tools/e2e/run.cjs
//   SHOTS=docs/screens: also writes the screenshots
const {RUN, Session, check, done, open, quit} = require("./lib.cjs");
const BOOKING = "pan.appointment.booking";

const shot = async (page, name, options = {}) => {
    if (process.env.SHOTS) {
        const width = page.viewportSize().width;
        await page.screenshot({path: `${process.env.SHOTS}/${name}-${width}.png`, ...options});
    }
};
const fits = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth || "wider than the screen");

(async () => {
    const admin = await new Session().login("admin");
    const intro = await admin.ref("pan_appointments.demo_type_intro");
    const table = await admin.ref("pan_appointments.demo_type_table");
    const booked = async (email) =>
        (await admin.call(BOOKING, "search_read", [[["email", "=", email]], ["state", "start", "tz", "places", "user_id", "resource_ids", "answer_ids"]]))[0];
    const mails = (email, subject) => admin.count("mail.mail", ["|", ["email_to", "ilike", email], ["recipient_ids.email", "=", email], ["subject", "=like", `${subject}%`]]);

    // From the list to a time. Takes the last time of the day, so that runs do not get in each other's way.
    const pickTime = async (page) => {
        await page.waitForSelector(".o_pan_times .btn");
        await page.locator(".o_pan_times .btn").last().click();
    };
    const fill = async (page, email) => {
        await page.fill("#name", `Ann ${RUN}`);
        await page.fill("#email", email);
    };

    for (const phone of [false, true]) {
        const width = phone ? 390 : 1440;
        const email = `ann-${width}-${RUN}@example.com`;
        await check("E01", `a customer books an introduction, ${width} wide`, async () => {
            const u = await open(null, {phone});
            const {page} = u;
            await u.go("appointments");
            await shot(page, "types");
            await page.click("text=Introduction");
            await page.waitForSelector(".o_pan_day[aria-pressed=true]");
            await pickTime(page);
            await page.waitForTimeout(500);
            await shot(page, "time", {fullPage: true});
            await page.locator(".o_pan_person:not(.d-none)").first().click();
            await page.waitForSelector(".o_pan_form");
            await fill(page, email);
            await page.selectOption("select[id^=question]", {index: 1});
            const form = await fits(page);
            await shot(page, "details", {fullPage: true});
            await page.click(".o_pan_form button[type=submit]");
            await page.waitForSelector("h1:has-text('Booked')");
            await shot(page, "booked", {fullPage: true});
            const b = await booked(email);
            const got = [form, await fits(page), b.state, b.answer_ids.length, await mails(email, "Booked"), u.errors.length];
            await u.close();
            return JSON.stringify(got) === JSON.stringify([true, true, "booked", 1, 1, 0]) || [got, u.errors];
        });
    }

    await check("E02", "somebody in New York sees their own clock, moves it and cancels it", async () => {
        const email = `york-${RUN}@example.com`;
        // Without a place to go to, the clock is that of the customer.
        const online = await admin.create("pan.appointment.type", {
            name: `Online ${RUN}`, is_published: true, location_id: false, videocall: "discuss", assign: "time_first",
            user_ids: [[6, 0, (await admin.call("pan.appointment.type", "read", [[intro], ["user_ids"]]))[0].user_ids]],
        });
        const u = await open(null, {tz: "America/New_York", phone: true});
        const {page} = u;
        await u.go(`appointments/${online}`);
        await page.waitForSelector(".o_pan_day");
        if ((await page.inputValue("select[name=tz]")) !== "America/New_York") {
            return "another time zone";
        }
        await pickTime(page);
        await page.locator(".o_pan_person:not(.d-none)").first().click();
        await fill(page, email);
        await page.click(".o_pan_form button[type=submit]");
        await page.waitForSelector("h1:has-text('Booked')");
        const first = await booked(email);
        await page.click("a:has-text('Move')");
        await page.waitForSelector(".o_pan_times .btn");
        await page.locator(".o_pan_times .btn").first().click();
        if (await page.locator(".o_pan_choose_who:not(.d-none)").count()) {
            await page.locator(".o_pan_person:not(.d-none)").first().click();
        }
        await shot(page, "move", {fullPage: true});
        await page.click(".o_pan_move button");
        await page.waitForSelector("h1:has-text('Booked')");
        const second = await booked(email);
        await page.click("summary");
        await page.fill("#reason", "On holiday");
        await page.click(".btn-danger");
        await page.waitForSelector("h1:has-text('Cancelled')");
        const last = await booked(email);
        const got = [first.tz, first.start !== second.start, last.state, await mails(email, "Moved"), await mails(email, "Cancelled"), u.errors.length];
        await u.close();
        return JSON.stringify(got) === JSON.stringify(["America/New_York", true, "cancelled", 1, 1, 0]) || [got, u.errors];
    });

    await check("E03", "a table for 5", async () => {
        const email = `table-${RUN}@example.com`;
        const u = await open(null);
        const {page} = u;
        await u.go(`appointments/${table}`);
        await page.selectOption("select[name=places]", "5");
        await u.settle();
        await shot(page, "table");
        await pickTime(page);
        await page.waitForSelector(".o_pan_form");
        await fill(page, email);
        await page.click(".o_pan_form button[type=submit]");
        await page.waitForSelector("h1:has-text('Booked')");
        const b = await booked(email);
        const got = [b.places, b.resource_ids.length > 0, u.errors.length];
        await u.close();
        return JSON.stringify(got) === JSON.stringify([5, true, 0]) || [got, u.errors];
    });

    await check("E04", "with the keyboard only", async () => {
        const email = `keys-${RUN}@example.com`;
        const u = await open(null);
        const {page} = u;
        await u.go(`appointments/${intro}`);
        await page.waitForSelector(".o_pan_times .btn");
        const tabTo = async (selector) => {
            for (let i = 0; i < 80; i++) {
                await page.keyboard.press("Tab");
                if (await page.evaluate((s) => document.activeElement.matches(s), selector)) {
                    return;
                }
            }
            throw new Error(`Tab never got to ${selector}`);
        };
        await tabTo(".o_pan_day");
        await page.keyboard.press("Enter");
        await tabTo(".o_pan_times .btn");
        await page.keyboard.press("Enter");
        await tabTo(".o_pan_person");
        await page.keyboard.press("Enter");
        await page.waitForSelector(".o_pan_form");
        await tabTo("#name");
        await page.keyboard.type(`Kay ${RUN}`);
        await tabTo("#email");
        await page.keyboard.type(email);
        await tabTo("select[id^=question]");
        await page.keyboard.press("ArrowDown");
        await tabTo(".o_pan_form button[type=submit]");
        await page.keyboard.press("Enter");
        await page.waitForSelector("h1:has-text('Booked')");
        await u.close();
        return (await booked(email)).state === "booked";
    });

    await check("E05", "an administrator makes a type, publishes it and shares it", async () => {
        const name = `Advice ${RUN}`;
        const u = await open("admin");
        const {page} = u;
        await u.go("odoo/appointment-types/new");
        await page.fill(".o_field_widget[name=name] input", name);
        await page.click(".o_form_button_save");
        await u.settle();
        await page.click("button[name=action_toggle_published]");
        await u.settle();
        await shot(page, "type");
        const [type] = await admin.call("pan.appointment.type", "search_read", [[["name", "=", name]], ["is_published"]]);
        const visitor = await open(null);
        await visitor.go("appointments");
        const listed = await visitor.page.locator(`text=${name}`).count();
        await visitor.go(`appointments/${type.id}`);
        await visitor.page.waitForSelector(".o_pan_day");
        const got = [type.is_published, listed > 0, u.errors.length, visitor.errors.length];
        await visitor.close();
        await u.close();
        return JSON.stringify(got) === JSON.stringify([true, true, 0, 0]) || [got, u.errors, visitor.errors];
    });

    await check("E06", "the screens of the company open without errors", async () => {
        const wrong = [];
        for (const phone of [false, true]) {
            const u = await open("admin", {phone});
            for (const [path, name] of [["odoo/appointments-booked", "bookings"], ["odoo/appointment-types", "company-types"]]) {
                await u.go(path);
                await u.page.waitForSelector(".o_view_controller");
                await shot(u.page, name);
            }
            await u.go("odoo/appointments-booked");
            for (const view of phone ? [] : ["kanban", "calendar", "pivot", "graph", "list"]) {
                const button = u.page.locator(`.o_switch_view.o_${view}`);
                if (await button.count()) {
                    await button.click();
                    await u.settle();
                    await shot(u.page, `bookings-${view}`);
                }
            }
            wrong.push(...u.errors);
            await u.close();
        }
        return wrong.length ? wrong : true;
    });

    await check("E07", "what was typed is still there after choosing another time", async () => {
        const u = await open(null);
        const {page} = u;
        await u.go(`appointments/${intro}`);
        const toForm = async () => {
            await pickTime(page);
            await page.waitForTimeout(500);
            await page.locator(".o_pan_person:not(.d-none)").first().click();
            await page.waitForSelector(".o_pan_form");
        };
        await toForm();
        await fill(page, `twice-${RUN}@example.com`);
        await page.click("a:has-text('Change the time')");
        await toForm();
        const got = [await page.inputValue("#name"), await page.inputValue("#email"), u.errors.length];
        await u.close();
        return JSON.stringify(got) === JSON.stringify([`Ann ${RUN}`, `twice-${RUN}@example.com`, 0]) || got;
    });

    // A time tomorrow or later that nobody has, and an appointment with admin on it.
    const byHand = async (name, hour) => {
        const partner = await admin.create("res.partner", {name, email: `${name.toLowerCase().replace(/ /g, "-")}@example.com`});
        const day = new Date(Date.now() + 86400000 * (200 + (Date.now() % 5000))).toISOString().slice(0, 10);
        const uid = await admin.ref("base.user_admin");
        const values = {type_id: intro, partner_id: partner, user_id: uid, start: `${day} ${hour}:00:00`, stop: `${day} ${hour}:30:00`};
        return {id: await admin.create(BOOKING, values), day, values, partner};
    };

    await check("E08", "a taken time is refused with the reason, and a table is made without HR", async () => {
        const first = await byHand(`First ${RUN}`, "10");
        const second = await admin.create(BOOKING, {...first.values, start: `${first.day} 14:00:00`, stop: `${first.day} 14:30:00`});
        const u = await open("admin");
        const {page} = u;
        const start = page.locator("[data-field=start]").first();
        await u.go(`odoo/appointments-booked/${first.id}`);
        const taken = await start.getAttribute("value");
        await u.go(`odoo/appointments-booked/${second}`);
        await start.click();
        await page.locator("input[data-field=start]").fill(taken);
        await page.keyboard.press("Enter");
        await page.click(".o_form_button_save");
        await page.waitForSelector(".modal-dialog, .o_notification");
        const said = await page.locator(".modal-dialog, .o_notification").first().innerText();
        await u.close();
        const room = await admin.create("pan.appointment.resource", {name: `Terrace ${RUN}`, capacity: 4});
        await admin.call("pan.appointment.resource", "write", [[room], {name: `Garden ${RUN}`}]);
        const name = await admin.get("pan.appointment.resource", room, "name");
        return (/has another appointment at that time/.test(said) && name === `Garden ${RUN}`) || [said, taken, name];
    });

    await check("E09", "deleting the meeting asks for a reason first", async () => {
        const made = await byHand(`Third ${RUN}`, "11");
        const event = (await admin.get(BOOKING, made.id, "event_id"))[0];
        const u = await open("admin");
        const {page} = u;
        await u.go(`odoo/calendar.event/${event}`);
        await page.click(".o_cp_action_menus button");
        await page.click(".o-dropdown-item:has-text('Delete')");
        await page.waitForSelector(".modal-dialog");
        if (await page.locator(".modal-dialog .modal-footer button:has-text('Delete')").count()) {
            await page.click(".modal-dialog .modal-footer button:has-text('Delete')");
        }
        await page.waitForSelector(".modal-dialog .o_field_widget[name=reason]");
        const before = (await admin.call(BOOKING, "read", [[made.id], ["state"]]))[0].state;
        await page.fill(".modal-dialog .o_field_widget[name=reason] textarea", "We are closed");
        await page.click(".modal-dialog button[name=action_apply]");
        await u.settle(800);
        const after = (await admin.call(BOOKING, "read", [[made.id], ["state"]]))[0].state;
        const got = [before, after, u.errors.length];
        await u.close();
        return JSON.stringify(got) === JSON.stringify(["booked", "cancelled", 0]) || [got, u.errors];
    });

    await check("E10", "dragged to a taken time in the calendar, it goes back", async () => {
        const first = await byHand(`Fourth ${RUN}`, "09");
        const weeks = 3 + (Date.now() % 25);
        const today = new Date();
        const day = new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate() - today.getUTCDay() + 7 * weeks + 3));
        const iso = day.toISOString().slice(0, 10);
        const put = (id, hour) => admin.call(BOOKING, "write", [[id], {start: `${iso} ${hour}:00:00`, stop: `${iso} ${hour}:30:00`}]);
        await put(first.id, "09");
        const second = await admin.create(BOOKING, {...first.values, start: `${iso} 11:00:00`, stop: `${iso} 11:30:00`});
        const u = await open("admin");
        const {page} = u;
        const results = [];
        const events = {
            appointments: ["odoo/appointments-booked", first.id, second],
            calendar: ["odoo/calendar", ...(await Promise.all([first.id, second].map(async (id) => (await admin.get(BOOKING, id, "event_id"))[0])))],
        };
        for (const [name, [path, one, two]] of Object.entries(events)) {
            await u.go(path);
            if (name === "appointments") {
                await page.click(".o_switch_view.o_calendar");
            }
            await page.waitForSelector(".o_calendar_view .fc-timegrid");
            for (let i = 0; i < weeks; i++) {
                await page.click(".o_calendar_button_next");
                await page.waitForTimeout(150);
            }
            const at = (id) => page.locator(`.fc-event[data-event-id="${id}"]`).first();
            await at(two).waitFor();
            await at(two).scrollIntoViewIfNeeded();
            const [a, b] = [await at(one).boundingBox(), await at(two).boundingBox()];
            await page.mouse.move(b.x + b.width / 2, b.y + 4);
            await page.mouse.down();
            await page.mouse.move(b.x + b.width / 2, (a.y + b.y) / 2, {steps: 8});
            await page.mouse.move(a.x + a.width / 2, a.y + 4, {steps: 8});
            await page.mouse.up();
            await page.waitForSelector(".modal-dialog, .o_notification");
            const said = await page.locator(".modal-dialog, .o_notification").first().innerText();
            await page.locator(".modal-dialog .modal-footer button").first().click({timeout: 2000}).catch(() => {});
            await u.settle(500);
            const c = await at(two).boundingBox();
            results.push([name, /another appointment/.test(said) || said, Math.abs(c.y - b.y) < 5 || [b.y, c.y]]);
        }
        await u.close();
        return results.every((r) => r[1] === true && r[2] === true) || results;
    });

    await quit();
    done();
})();
