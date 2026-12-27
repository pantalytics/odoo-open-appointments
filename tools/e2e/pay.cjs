// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// A customer who pays before the appointment is booked, with Odoo's demo provider: no money moves and nobody is called.
// Needs pan_appointments_payment and payment_demo with its demo data. Makes a type, bookings and invoices, so run it on
// a database for testing. The numbers are the ones in docs/SCENARIOS.md.
//   BASE=http://127.0.0.1:8069 DB=appointments node tools/e2e/pay.cjs
//   SITE=8070: the port of the other website that S15 needs
//   SHOTS=/some/folder: also writes the screenshots
const http = require("http");
const {BASE, RUN, Session, check, done, open, quit} = require("./lib.cjs");
const SITE = Number(process.env.SITE || 8070);
const BOOKING = "pan.appointment.booking";
const FIELDS = ["state", "amount_total", "amount_paid", "invoice_id", "event_id", "activity_ids", "pay_until", "url"];

const shot = async (page, name) => {
    if (process.env.SHOTS) {
        const width = page.viewportSize().width;
        await page.screenshot({path: `${process.env.SHOTS}/${name}-${width}.png`, fullPage: true});
    }
};
const fits = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth || "wider than the screen");

(async () => {
    const admin = await new Session().login("admin");
    const uid = await admin.ref("base.user_admin");
    const product = await admin.create("product.product", {name: `Advice ${RUN}`, type: "service", list_price: 50});
    const person = await admin.create("res.users", {name: `Pia ${RUN}`, login: `pia-${RUN}`, email: `pia-${RUN}@example.com`});
    const kind = await admin.create("pan.appointment.type", {
        name: `Paid advice ${RUN}`, user_ids: [[6, 0, [person]]], user_id: uid, question_ids: [], is_published: true,
        interval: 1, min_schedule_hours: 0, respect_working_hours: false, has_payment: true, product_id: product,
        slot_ids: [1, 2, 3, 4, 5, 6, 7].map((day) => [0, 0, {weekday: `${day}`, start_hour: 8, end_hour: 18}]),
    });
    const cron = await admin.ref("payment.cron_post_process_payment_tx");
    const booked = async (email) =>
        (await admin.call(BOOKING, "search_read", [[["email", "=", email]], FIELDS], {order: "id desc"}))[0];
    const mails = (email, subject) => admin.count("mail.mail", ["|", ["email_to", "ilike", email], ["recipient_ids.email", "=", email], ["subject", "=like", `${subject}%`]]);
    const summaries = async (booking) =>
        (await admin.call("mail.activity", "search_read", [[["id", "in", booking.activity_ids]], ["summary"]])).map((a) => a.summary);

    const start = async (u, email, shots) => {
        const {page} = u;
        await u.go(`appointments/${kind}`);
        await page.waitForSelector(".o_pan_times .btn");
        if (shots) {
            await shot(page, "pay-1-time");
        }
        await page.locator(".o_pan_times .btn").last().click();
        await page.waitForSelector(".o_pan_form");
        await page.fill("#name", `Ann ${RUN}`);
        await page.fill("#email", email);
        if (shots) {
            await shot(page, "pay-2-details");
        }
        await page.click("text=Continue to Payment");
        await page.waitForSelector("#o_payment_form");
    };
    const pay = async (page, state) => {
        await page.locator("input[name=o_payment_radio]").first().check();
        await page.locator("#simulated_payment_state:visible").first().selectOption(state);
        await page.click("button[name=o_payment_submit_button]");
    };

    for (const phone of [false, true]) {
        const width = phone ? 390 : 1440;
        const email = `pay-${width}-${RUN}@example.com`;
        await check("P01", `a customer pays and is booked, ${width} wide`, async () => {
            const u = await open(null, {phone});
            const {page} = u;
            await start(u, email, true);
            const before = await booked(email);
            const quiet = await mails(email, "");
            const fit = await fits(page);
            await page.locator("input[name=o_payment_radio]").first().check();
            await u.settle();
            await shot(page, "pay-3-payment");
            await pay(page, "done");
            await page.waitForSelector("h1:has-text('Booked')", {timeout: 40000});
            await shot(page, "pay-4-booked");
            const b = await booked(email);
            const got = [before.state, Boolean(before.event_id), quiet, fit, await fits(page), b.state, b.amount_paid === b.amount_total,
                Boolean(b.invoice_id), Boolean(b.event_id), await mails(email, "Booked"), await mails(email, "Paid"), u.errors.length];
            await u.close();
            return JSON.stringify(got) === JSON.stringify(["unpaid", false, 0, true, true, "booked", true, true, true, 1, 1, 0]) || [got, u.errors];
        });
        await check("P05", `a payment that fails can be tried again, ${width} wide`, async () => {
            const u = await open(null, {phone});
            const mail = `fail-${width}-${RUN}@example.com`;
            await start(u, mail);
            await pay(u.page, "error");
            await u.page.waitForSelector("text=The payment did not work", {timeout: 40000});
            await shot(u.page, "pay-5-failed");
            await pay(u.page, "done");
            await u.page.waitForSelector("h1:has-text('Booked')", {timeout: 40000});
            const b = await booked(mail);
            await u.close();
            return (b.state === "booked" && b.amount_paid === b.amount_total) || b;
        });
        await check("P06", `a payment that is on its way, ${width} wide`, async () => {
            const u = await open(null, {phone});
            const mail = `wait-${width}-${RUN}@example.com`;
            await start(u, mail);
            await pay(u.page, "pending");
            await u.page.waitForTimeout(6000);
            const b = await booked(mail);
            await u.page.goto(b.url);
            await u.page.waitForSelector("h1:has-text('Waiting for your payment')");
            await shot(u.page, "pay-6-waiting");
            await admin.call(BOOKING, "action_payment_received", [[b.id]]);
            await u.page.reload();
            await u.page.waitForSelector("h1:has-text('Booked')");
            const told = [await mails(mail, "To pay"), await mails(mail, "Booked")];
            await u.close();
            return JSON.stringify(told) === "[1,1]" || told;
        });
    }

    await check("P04", "the browser is closed right after paying", async () => {
        const u = await open(null);
        const mail = `gone-${RUN}@example.com`;
        await start(u, mail);
        const answered = u.page.waitForResponse((r) => r.url().includes("simulate_payment"));
        await u.page.route("**/payment/status**", (route) => route.abort());
        await pay(u.page, "done");
        await answered;
        await u.close();
        const before = await booked(mail);
        await admin.call("ir.cron", "method_direct_trigger", [[cron]]);
        const after = await booked(mail);
        return (before.state === "unpaid" && after.state === "booked" && Boolean(after.invoice_id)) || [before, after];
    });

    await check("P07", "two tabs, paid in both: booked once, and somebody gives the other back", async () => {
        const u = await open(null);
        const mail = `tabs-${RUN}@example.com`;
        await start(u, mail);
        const other = await u.context.newPage();
        await other.goto(u.page.url());
        await other.waitForSelector("#o_payment_form");
        // The second one is asked for before the first is paid
        let release;
        const held = new Promise((resolve) => (release = resolve));
        await other.route("**/payment/demo/simulate_payment", async (route) => {
            await held;
            await route.continue();
        });
        const asked = other.waitForResponse((r) => new URL(r.url()).pathname.endsWith("/transaction"));
        await pay(other, "done");
        await asked;
        await pay(u.page, "done");
        await u.page.waitForSelector("h1:has-text('Booked')", {timeout: 40000});
        release();
        await other.waitForSelector("h1:has-text('Booked')", {timeout: 40000});
        await other.waitForSelector("text=You get");
        // Odoo's waiting page looks at one payment of a visitor, so the scheduled action does the other
        await admin.call("ir.cron", "method_direct_trigger", [[cron]]);
        await shot(other, "pay-7-twice");
        const b = await booked(mail);
        await u.close();
        const got = [b.state, b.amount_paid === 2 * b.amount_total, await summaries(b), await mails(mail, "You get your money back")];
        return JSON.stringify(got) === JSON.stringify(["booked", true, ["Paid twice"], 1]) || got;
    });

    await check("P11", "another time instead, and the first one is free at once", async () => {
        const u = await open(null);
        const mail = `other-${RUN}@example.com`;
        await start(u, mail);
        await u.page.click("text=Choose Another Time");
        await u.page.waitForSelector(".o_pan_times .btn");
        const b = await booked(mail);
        await start(u, mail);
        const again = await booked(mail);
        await u.close();
        return (b.state === "cancelled" && again.state === "unpaid" && again.id !== b.id) || [b, again];
    });

    await check("P30", "away from the payment page, and another time, with one open booking per customer", async () => {
        await admin.call("pan.appointment.type", "write", [[kind], {customer_limit: 1}]);
        const u = await open(null);
        const mail = `left-${RUN}@example.com`;
        try {
            await start(u, mail);
            const b = await booked(mail);
            await start(u, mail);
            const again = await booked(mail);
            // Now with a payment on its way: they get to see that one
            await pay(u.page, "pending");
            await u.page.waitForTimeout(6000);
            await u.go(`appointments/${kind}`);
            await u.page.locator(".o_pan_times .btn").last().click();
            await u.page.fill("#name", `Ann ${RUN}`);
            await u.page.fill("#email", mail);
            await u.page.click("text=Continue to Payment");
            await u.page.waitForSelector("h1:has-text('Waiting for your payment')");
            await u.page.waitForSelector("text=Choose Another Time");
            const last = await booked(mail);
            return ((await admin.get(BOOKING, b.id, "state")) === "cancelled" && last.id === again.id) || [b, again, last];
        } finally {
            await u.close();
            await admin.call("pan.appointment.type", "write", [[kind], {customer_limit: 0}]);
        }
    });

    await check("P31", "a payment that the office captures by hand: invoice paid", async () => {
        const [demo] = await admin.call("payment.provider", "search", [[["code", "=", "demo"], ["state", "=", "test"]]]);
        await admin.call("payment.provider", "write", [[demo], {capture_manually: true}]);
        const u = await open(null);
        const mail = `capture-${RUN}@example.com`;
        try {
            await start(u, mail);
            await pay(u.page, "done");
            await u.page.waitForSelector("text=We have your payment", {timeout: 40000});
            const before = await booked(mail);
            const told = await summaries(before);
            const form = await open("admin");
            await form.go(`odoo/pan.appointment.booking/${before.id}`);
            await form.page.waitForSelector("button[name=action_open_payments]");
            const received = await form.page.locator("button[name=action_payment_received]").count();
            await shot(form.page, "pay-11-authorized");
            await form.close();
            const [paying] = await admin.call("payment.transaction", "search", [[["pan_booking_id", "=", before.id]]]);
            const wizard = await admin.call("payment.transaction", "action_capture", [[paying]]);
            const context = wizard.context;
            const [capture] = await admin.call("payment.capture.wizard", "create", [[{transaction_ids: [[6, 0, [paying]]]}]], {context});
            await admin.call("payment.capture.wizard", "action_capture", [[capture]], {context});
            await admin.call("ir.cron", "method_direct_trigger", [[cron]]);
            const b = await booked(mail);
            const left = b.invoice_id && (await admin.get("account.move", b.invoice_id[0], "amount_residual"));
            const got = [before.state, told, received, b.state, left, b.amount_paid === b.amount_total, await summaries(b)];
            return JSON.stringify(got) === JSON.stringify(["unpaid", ["Capture the payment"], 0, "booked", 0, true, []]) || got;
        } finally {
            await u.close();
            await admin.call("payment.provider", "write", [[demo], {capture_manually: false}]);
        }
    });

    for (const phone of [false, true]) {
        const width = phone ? 390 : 1440;
        await check("P38", `a transfer comes in after another time was chosen, and the office opens the appointment again, ${width} wide`, async () => {
            const mail = `after-${width}-${RUN}@example.com`;
            const u = await open(null);
            await start(u, mail);
            await pay(u.page, "pending");
            await u.page.waitForTimeout(6000);
            const b = await booked(mail);
            await u.page.goto(b.url);
            await u.page.click("button:has-text('Choose Another Time')");
            await u.page.waitForSelector(".o_pan_times .btn");
            const form = await open("admin", {phone});
            const {page} = form;
            const button = page.locator("button[name=action_payment_received]:visible");
            const look = async () => {
                await form.go(`odoo/pan.appointment.booking/${b.id}`);
                await page.waitForSelector("[name=amount_paid]");
                await form.settle();
                const more = page.locator(".o_statusbar_buttons .dropdown-toggle:visible, .o_statusbar_buttons button:has(.oi-ellipsis-v):visible");
                if (!(await button.count()) && (await more.count())) {
                    await more.first().click();
                    await page.waitForTimeout(500);
                }
            };
            await look();
            const seen = await button.count();
            await shot(page, "pay-12-received-late");
            await button.click();
            await form.settle();
            const late = await booked(mail);
            const told = await summaries(late);
            await admin.call(BOOKING, "action_book_again", [[b.id]]);
            const again = await booked(mail);
            const left = again.invoice_id && (await admin.get("account.move", again.invoice_id[0], "amount_residual"));
            await look();
            const gone = await button.count();
            await shot(page, "pay-13-open-again");
            await u.page.goto(b.url);
            await u.page.waitForSelector("h1:has-text('Booked')");
            const back = await u.page.locator("text=You get").count();
            const got = [seen, late.state, told, again.state, left, await summaries(again), gone, back, form.errors.length];
            await form.close();
            await u.close();
            return JSON.stringify(got) === JSON.stringify([1, "cancelled", ["Paid too late"], "booked", 0, [], 0, 0, 0]) || got;
        });
    }

    await check("P12", "the customer cancels, and the office hears that it was paid", async () => {
        const mail = `pay-1440-${RUN}@example.com`;
        const u = await open(null);
        await u.page.goto((await booked(mail)).url);
        await u.page.click("summary:has-text('Cancel Appointment')");
        await u.page.click("button:has-text('Cancel Appointment')");
        await u.page.waitForSelector("text=For a refund, contact");
        await shot(u.page, "pay-8-cancelled");
        const b = await booked(mail);
        await u.close();
        return JSON.stringify(await summaries(b)) === '["Cancelled, was paid"]' || (await summaries(b));
    });

    for (const phone of [false, true]) {
        await check("P02", `the administrator sets a price and looks at a payment, ${phone ? 390 : 1440} wide`, async () => {
            const u = await open("admin", {phone});
            const {page} = u;
            await u.go(`odoo/pan.appointment.type/${kind}`);
            await page.click(".o_notebook .nav-link:has-text('Booking')");
            await page.waitForSelector("[name=has_payment]");
            await shot(page, "pay-9-type");
            await page.locator("[name=has_payment]").scrollIntoViewIfNeeded();
            if (process.env.SHOTS) {
                await page.screenshot({path: `${process.env.SHOTS}/pay-9b-type-${page.viewportSize().width}.png`});
            }
            for (const mail of [`pay-1440-${RUN}`, `pay-390-${RUN}`]) {
                const b = await booked(`${mail}@example.com`);
                await u.go(`odoo/pan.appointment.booking/${b.id}`);
                await page.waitForSelector("[name=amount_paid]");
                await shot(page, `pay-10-${b.state}`);
            }
            const errors = u.errors;
            await u.close();
            return !errors.length || errors;
        });
    }
    await check("S15", "a customer pays from a frame on another website", async () => {
        const invite = await admin.create("pan.appointment.invite", {type_ids: [[6, 0, [kind]]], embed_sites: `http://localhost:${SITE}`});
        const [{embed_html}] = await admin.call("pan.appointment.invite", "read", [[invite], ["embed_html"]]);
        const site = http.createServer((req, res) => {
            res.writeHead(200, {"content-type": "text/html; charset=utf-8"});
            res.end(`<!DOCTYPE html><body>${embed_html}</body>`);
        });
        await new Promise((ok) => site.listen(SITE, ok));
        const u = await open(null, {});
        const mail = `frame-${RUN}@example.com`;
        try {
            await u.page.goto(`http://localhost:${SITE}/`);
            const frame = u.page.frameLocator("iframe");
            await frame.locator(".o_pan_times .btn").last().click();
            await frame.locator("#name").fill(`Ann ${RUN}`);
            await frame.locator("#email").fill(mail);
            await frame.locator("text=Continue to Payment").click();
            await frame.locator(".o_pan_pay").waitFor();
            await shot(u.page, "pay-7-frame");
            const [own] = await Promise.all([u.page.context().waitForEvent("page"), frame.locator("a:text-is('Pay')").click()]);
            await own.waitForSelector("#o_payment_form");
            await pay(own, "done");
            await own.waitForSelector("h1:has-text('Booked')", {timeout: 40000});
            await own.close();
            // Chromium without a screen hides no page behind another: say so as a browser would
            await u.page.frames()[1].evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
            await frame.locator("h1:has-text('Booked')").waitFor();
            await shot(u.page, "pay-8-frame-booked");
            const b = await booked(mail);
            return (b.state === "booked" && (await mails(mail, "Booked")) === 1) || b;
        } finally {
            await u.close();
            site.close();
        }
    });
    await quit();
    done();
})();
