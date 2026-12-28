// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// The timeline of people and of tables, with a mouse and on a phone. Needs pan_appointments_timeline and demo data, and makes
// types, tables and bookings (names end in RUN). The numbers are the ones in docs/SCENARIOS.md.
//   BASE=http://127.0.0.1:8069 DB=appointments node tools/e2e/timeline.cjs
//   SHOTS=docs/screens: also writes the screenshots
const {RUN, Session, check, done, open, quit} = require("./lib.cjs");
const BOOKING = "pan.appointment.booking";

const shot = async (page, name) => {
    if (process.env.SHOTS) {
        await page.screenshot({path: `${process.env.SHOTS}/${name}-${page.viewportSize().width}.png`});
    }
};
const same = (got, wanted) => JSON.stringify(got) === JSON.stringify(wanted) || [got, wanted];

(async () => {
    const admin = await new Session().login("admin");
    const context = {lang: "en_US", tz: "Europe/Amsterdam"};
    await admin.call("res.users", "write", [[2], {tz: "Europe/Amsterdam"}]);
    // A Wednesday, one to two weeks from now. Moments are UTC, the screen is Amsterdam.
    const now = new Date();
    const ahead = ((3 - now.getDay() + 7) % 7) + 7;
    const day = new Date(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate() + ahead));
    const iso = day.toISOString().slice(0, 10);
    const zone = new Intl.DateTimeFormat("en", {timeZone: "Europe/Amsterdam", timeZoneName: "shortOffset"}).format(day);
    const offset = Number(zone.match(/GMT\+(\d)/)[1]);
    const at = (hour, minute = 0) => `${iso} ${String(hour - offset).padStart(2, "0")}:${String(minute).padStart(2, "0")}:00`;

    const slot_ids = [1, 2, 3, 4, 5, 6, 7].map((d) => [0, 0, {weekday: String(d), start_hour: 11, end_hour: 22}]);
    const common = {slot_ids, tz: "Europe/Amsterdam", question_ids: [[5]], reminder_ids: [[5]], min_schedule_hours: 0};
    const table = (n, capacity, extra = {}) => admin.create("pan.appointment.resource", {name: `Table ${n} ${RUN}`, sequence: n, capacity, ...extra});
    const tables = [await table(1, 2), await table(2, 4), await table(3, 6), await table(4, 8, {shareable: true})];
    const dinner = await admin.create("pan.appointment.type", {
        ...common, name: `Dinner ${RUN}`, duration: 1.5, based_on: "resources", manage_capacity: true, user_id: 2,
        user_ids: [[5]], resource_ids: [[6, 0, tables]],
    });
    const group = await admin.ref("base.group_user");
    const person = (name) =>
        admin.create("res.users", {
            name: `${name} ${RUN}`, login: `${name}-${RUN}`.toLowerCase(), password: `${name}-${RUN}`.toLowerCase(),
            email: `${name}-${RUN}@example.com`.toLowerCase(), group_ids: [[6, 0, [group]]], tz: "Europe/Amsterdam",
        });
    const [ann, bob] = [await person("Ann"), await person("Bob")];
    const advice = await admin.create("pan.appointment.type", {...common, name: `Advice ${RUN}`, duration: 1, user_ids: [[6, 0, [ann, bob]]]});
    const book = (name, start, stop, vals) =>
        admin.create(BOOKING, {contact_name: `${name} ${RUN}`, email: `${name}-${RUN}@example.com`.toLowerCase(), start, stop, ...vals});
    const read = async (id) => (await admin.call(BOOKING, "read", [[id], ["start", "stop", "state", "user_id", "resource_ids", "places"]]))[0];
    const mails = (name) => admin.count("mail.mail", [["recipient_ids.email", "=", `${name}-${RUN}@example.com`.toLowerCase()]]);
    const dine = (name, from, to, places, ids, extra = {}) =>
        book(name, from, to, {type_id: dinner, places, resource_ids: [[6, 0, ids]], ...extra});

    const carla = await dine("Carla", at(12), at(13, 30), 3, [tables[1]]);
    const dirk = await dine("Dirk", at(14), at(16), 6, [tables[0], tables[1]]);
    const eva = await dine("Eva", at(12), at(14), 5, [tables[2]], {state: "request"});
    await dine("Femke", at(18), at(20), 3, [tables[3]]);
    await dine("Gijs", at(18), at(20), 2, [tables[3]]);
    const hugo = await book("Hugo", at(11), at(12), {type_id: advice, user_id: ann});
    const ilse = await book("Ilse", at(13), at(14), {type_id: advice, user_id: bob});
    const joost = await book("Joost", at(15), at(16), {type_id: advice, user_id: ann, state: "request"});

    /** The timeline of that day, with only the rows of this run. */
    const show = async (u, path, search, scale = "day") => {
        const {page} = u;
        await u.go(`odoo/${path}`);
        await page.waitForSelector(".o_pan_gantt");
        if (page.viewportSize().width < 500) {
            await page.locator(".o_control_panel_navigation button:has(.fa-search), button.o_mobile_search_button, .o_control_panel .fa-search").first().click().catch(() => {});
        }
        await page.fill(".o_searchview_input", search);
        await page.locator(".o_searchview_autocomplete .o-dropdown-item, .o_searchview_autocomplete li").filter({hasText: "Type"}).first().click();
        await u.settle(200);
        // The view remembers the scale
        await setScale(u, "day");
        for (let i = 0; i < ahead; i++) {
            await page.click(".o_pan_gantt_next");
            await page.waitForTimeout(60);
        }
        if (scale !== "day") {
            await setScale(u, scale);
        }
        await u.settle(300);
    };
    const setScale = async (u, scale) => {
        await u.page.click(".o_pan_gantt_bar_top .dropdown-toggle");
        await u.page.locator(`.o-dropdown--menu .o_scale_button_${scale}`).click();
        await u.settle(200);
    };
    const bar = (page, id, n = 0) => page.locator(`.o_pan_gantt_bar[data-id="${id}"]`).nth(n);
    const row = (page, name) => page.locator(".o_pan_gantt_row", {hasText: name});
    /** The middle of a row at an hour of the day. */
    const spot = async (page, name, hour) => {
        const cells = await row(page, name).locator(".o_pan_gantt_cells").boundingBox();
        return [cells.x + (cells.width * hour) / 24, cells.y + cells.height / 2];
    };
    /** Until what a drop asked of the server is answered: no request for a third of a second. */
    const quiet = (page) => {
        let [pending, last] = [0, Date.now()];
        const count = (step) => (request) => {
            if (/call_kw|call_button/.test(request.url())) {
                pending += step;
                last = Date.now();
            }
        };
        const [asked, answered] = [count(1), count(-1)];
        page.on("request", asked).on("requestfinished", answered).on("requestfailed", answered);
        return async () => {
            while (pending > 0 || Date.now() - last < 350) {
                await page.waitForTimeout(50);
            }
            page.off("request", asked).off("requestfinished", answered).off("requestfailed", answered);
        };
    };
    const drag = async (page, from, to, steps = 12) => {
        const answered = quiet(page);
        await page.mouse.move(...from);
        await page.mouse.down();
        await page.mouse.move((from[0] + to[0]) / 2, (from[1] + to[1]) / 2, {steps});
        await page.mouse.move(...to, {steps});
        await page.mouse.up();
        await page.waitForTimeout(100);
        await answered();
    };
    /** Takes a bar at its first quarter of an hour, and lets it go with its start there. */
    const move = async (page, id, name, hour, n = 0) => {
        const box = await bar(page, id, n).boundingBox();
        const [x, y] = await spot(page, name, hour);
        await drag(page, [box.x + 12, box.y + box.height / 2], [x + 12, y]);
    };
    const said = (page) => page.locator(".modal-dialog, .o_notification").allInnerTexts();
    const dismiss = async (page) => {
        await page.locator(".modal-dialog .modal-footer button").first().click({timeout: 2000}).catch(() => {});
        await page.waitForTimeout(300);
    };

    const u = await open("admin");
    const {page} = u;

    await check("T01", "people and tables, also without a booking, with hours and closed time", async () => {
        await show(u, "appointments-people", `Advice ${RUN}`);
        await shot(page, "timeline-people");
        const people = await page.locator(".o_pan_gantt_label").allInnerTexts();
        await show(u, "appointments-resources", `Dinner ${RUN}`);
        await shot(page, "timeline-tables");
        const rows = (await page.locator(".o_pan_gantt_label").allInnerTexts()).map((t) => t.replace(RUN, "").replace(/\s+/g, " ").trim());
        const closed = await row(page, "Table 1").locator(".o_pan_gantt_closed").count();
        return same(
            [people.length, rows, closed, await page.locator(`.o_pan_gantt_bar[data-id="${dirk}"]`).count()],
            [2, ["Table 1 2 of 2 people 2:00 / 11:00", "Table 2 4 of 4 people 3:30 / 11:00", "Table 3 5 of 6 people 2:00 / 11:00", "Table 4 5 of 8 people 1:15 / 11:00"], 2, 2]
        );
    });

    await check("T02", "dragged to another time and table: moved, one mail", async () => {
        const before = await mails("Carla");
        await move(page, carla, "Table 3", 16);
        const b = await read(carla);
        return same([b.start, b.stop, b.resource_ids, (await mails("Carla")) - before], [at(16), at(17, 30), [tables[2]], 1]);
    });

    await check("T03", "dragged to a table that is taken: the reason, and back", async () => {
        const box = await bar(page, carla).boundingBox();
        await move(page, carla, "Table 3", 12.5);
        const text = (await said(page)).join();
        await shot(page, "timeline-refused");
        await dismiss(page);
        const after = await bar(page, carla).boundingBox();
        const b = await read(carla);
        return same([/is taken at that time/.test(text) || text, b.start, Math.abs(after.x - box.x) < 3], [true, at(16), true]);
    });

    await check("T04", "a longer visit by its end, and too many people for the table is told", async () => {
        const box = await bar(page, carla).boundingBox();
        const [x] = await spot(page, "Table 3", 18);
        await drag(page, [box.x + box.width - 3, box.y + box.height / 2], [x, box.y + box.height / 2]);
        const longer = await read(carla);
        await move(page, carla, "Table 1", 17);
        await page.waitForSelector(".o_notification");
        const text = (await said(page)).join();
        await shot(page, "timeline-warned");
        const b = await read(carla);
        return same([longer.stop, b.start, b.resource_ids, /There is room for 2 people/.test(text) || text], [at(18), at(17), [tables[0]], true]);
    });

    await check("T05", "two tables together: one is swapped, the other stays", async () => {
        const first = await row(page, "Table 1").locator(`.o_pan_gantt_bar[data-id="${dirk}"]`).boundingBox();
        const [x, y] = await spot(page, "Table 3", 14);
        await drag(page, [first.x + 12, first.y + first.height / 2], [x + 12, y]);
        const swapped = await read(dirk);
        const box = await row(page, "Table 2").locator(`.o_pan_gantt_bar[data-id="${dirk}"]`).boundingBox();
        const [x2, y2] = await spot(page, "Table 3", 15);
        await drag(page, [box.x + 12, box.y + box.height / 2], [x2 + 12, y2]);
        const later = await read(dirk);
        return same([swapped.resource_ids.sort(), later.resource_ids.sort(), later.start], [[tables[1], tables[2]], [tables[1], tables[2]], at(15)]);
    });

    await check("T06", "a stretch on an empty table: a new appointment with table, type and time", async () => {
        const [x, y] = await spot(page, "Table 1", 19);
        const [x2] = await spot(page, "Table 1", 21);
        await drag(page, [x + 2, y], [x2 - 2, y]);
        await shot(page, "timeline-choice");
        await page.click(".modal-dialog button:has-text('New Appointment')");
        await page.waitForSelector(".modal-dialog .o_form_view");
        await page.waitForTimeout(500);
        await shot(page, "timeline-new");
        await page.fill(".modal-dialog .o_field_widget[name=contact_name] input", `Karin ${RUN}`);
        await page.fill(".modal-dialog .o_field_widget[name=email] input", `karin-${RUN}@example.com`);
        await page.click(".modal-dialog .o_form_button_save");
        await u.settle(900);
        const [b] = await admin.call(BOOKING, "search_read", [[["contact_name", "=", `Karin ${RUN}`]], ["start", "stop", "type_id", "resource_ids"]]);
        return same([b.start, b.stop, b.type_id[0], b.resource_ids, await bar(page, b.id).count()], [at(19), at(21), dinner, [tables[0]], 1]);
    });

    await check("T07", "a stretch on an empty table: closed", async () => {
        const [x, y] = await spot(page, "Table 2", 19);
        const [x2] = await spot(page, "Table 2", 21);
        await drag(page, [x + 2, y], [x2 - 2, y]);
        await page.click(".modal-dialog button:has-text('Close Resource')");
        await page.waitForSelector(".modal-dialog .o_field_widget[name=reason]");
        await page.waitForTimeout(400);
        await shot(page, "timeline-close");
        await page.fill(".modal-dialog .o_field_widget[name=reason] input", "Broken leg");
        await page.click(".modal-dialog button[name=action_apply]");
        await u.settle(900);
        const closed = row(page, "Table 2").locator(".o_pan_gantt_closed_reason");
        const leave = await admin.call("resource.calendar.leaves", "search_read", [[["resource_id.name", "=", `Table 2 ${RUN}`]], ["date_from", "date_to"]]);
        return same(
            [leave.map((l) => [l.date_from, l.date_to]), await closed.count(), await closed.getAttribute("title"), (await page.content()).includes("Broken leg")],
            [[[at(19), at(21)]], 1, "Closed", false]
        );
    });

    await check("T08", "changed by a colleague meanwhile: refused, and the screen is up to date", async () => {
        await admin.call(BOOKING, "write", [[eva], {start: at(19), stop: at(21)}]);
        await move(page, eva, "Table 3", 21.5);
        const text = (await said(page)).join();
        await dismiss(page);
        const b = await read(eva);
        const box = await bar(page, eva).boundingBox();
        const [x] = await spot(page, "Table 3", 19);
        const moved = [/Somebody changed this/.test(text) || text, b.start, Math.abs(box.x - x) < 3];
        // Cancelled, at the same time
        await admin.call(BOOKING, "write", [[eva], {state: "cancelled"}]);
        await move(page, eva, "Table 3", 21.5);
        const other = (await said(page)).join();
        await dismiss(page);
        return same([...moved, /cancelled this appointment/.test(other) || other, await bar(page, eva).count()], [true, at(19), true, true, 0]);
    });

    await check("T09", "to another person; the form confirms a request from the timeline", async () => {
        await show(u, "appointments-people", `Advice ${RUN}`);
        await move(page, hugo, "Bob", 11);
        const b = await read(hugo);
        await bar(page, joost).dblclick();
        await page.waitForSelector(".modal-dialog button[name=action_confirm]");
        await page.click(".modal-dialog button[name=action_confirm]");
        await page.waitForTimeout(800);
        await shot(page, "timeline-form");
        await page.click(".modal-dialog .btn-close, .modal-dialog .o_form_button_cancel");
        await u.settle(600);
        const color = await bar(page, joost).getAttribute("class");
        return same([b.user_id[0], b.start, (await read(joost)).state, /color_4/.test(color) && !/dashed/.test(color)], [bob, at(11), "booked", true]);
    });

    await check("T10", "every status has its color, and a cancelled one shows when asked", async () => {
        await admin.call(BOOKING, "write", [[ilse], {state: "cancelled"}]);
        await page.click(".o_searchview_facet:has-text('Not Cancelled') .o_facet_remove");
        await u.settle(500);
        const got = [/color_0/.test(await bar(page, ilse).getAttribute("class")), /Cancelled/.test(await bar(page, ilse).getAttribute("aria-label"))];
        const box = await bar(page, ilse).boundingBox();
        await drag(page, [box.x + 12, box.y + 8], [box.x + 112, box.y + 8]);
        await shot(page, "timeline-cancelled");
        const forms = await page.locator(".modal-dialog").count();
        return same([...got, (await read(ilse)).start, forms], [true, true, at(13), 0]);
    });

    for (const [scale, id] of [["week", "T11"], ["month", "T11"]]) {
        await check(id, `the ${scale}: moved by days, the hour stays`, async () => {
            await show(u, "appointments-resources", `Dinner ${RUN}`, scale);
            await shot(page, `timeline-${scale}`);
            const box = await bar(page, dirk).boundingBox();
            const step = (await page.locator(".o_pan_gantt_column").nth(1).boundingBox()).width * (scale === "week" ? 1 : 2);
            const before = await read(dirk);
            const middle = box.x + box.width / 2;
            await drag(page, [middle, box.y + 10], [middle + step, box.y + 10]);
            const after = await read(dirk);
            const days = (new Date(after.start) - new Date(before.start)) / 86400000;
            return same([days, after.resource_ids.length], [scale === "week" ? 1 : 2, 2]);
        });
    }

    await check("T12", "an employee sees their own and drags nothing", async () => {
        const e = await open(`ann-${RUN}`.toLowerCase());
        await e.go("odoo/appointments-people");
        for (let i = 0; i < ahead; i++) {
            await e.page.click(".o_pan_gantt_next");
            await e.page.waitForTimeout(60);
        }
        await e.settle(300);
        const rows = await e.page.locator(".o_pan_gantt_label").allInnerTexts();
        const ids = await e.page.locator(".o_pan_gantt_bar").evaluateAll((all) => all.map((b) => Number(b.dataset.id)));
        const box = await bar(e.page, joost).boundingBox();
        await drag(e.page, [box.x + 12, box.y + 8], [box.x + 150, box.y + 8]);
        await shot(e.page, "timeline-employee");
        const got = [rows.length, ids, (await read(joost)).start, await e.page.locator(".o_pan_gantt_cells_new, .o_control_panel button:has-text('New')").count(), e.errors];
        await e.close();
        return same(got, [1, [joost], at(15), 0, []]);
    });

    await check("T13", "on a phone: everything fits, a tap makes an appointment", async () => {
        const p = await open("admin", {phone: true});
        await show(p, "appointments-resources", `Dinner ${RUN}`);
        await shot(p.page, "timeline-tables");
        const fits = await p.page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
        await p.page.locator(".o_pan_gantt_cells").nth(1).scrollIntoViewIfNeeded();
        const box = await p.page.locator(".o_pan_gantt_row").nth(1).boundingBox();
        await p.page.touchscreen.tap(300, box.y + box.height / 2);
        await p.page.waitForSelector(".modal-dialog .o_form_view, .modal .o_form_view");
        await p.page.waitForTimeout(500);
        await shot(p.page, "timeline-new");
        const name = await p.page.locator(".modal .o_field_widget[name=resource_ids]").innerText();
        await p.close();
        return same([fits, name.includes("Table 2")], [true, true]);
    });

    await u.close();
    await quit();
    done();
})();
