// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// A customer in a hurry: presses twice, goes back, has two tabs, an old screen, types nonsense. On a phone and on 1440.
// Uses the demo data and makes bookings, so run it on a database for testing.
//   BASE=http://127.0.0.1:8069 DB=appointments node tools/e2e/hasty.cjs
//   SHOTS=docs/screens: also writes the screenshots
const {BASE, RUN, Session, check, done, open, quit} = require("./lib.cjs");
const BOOKING = "pan.appointment.booking";

(async () => {
    const admin = await new Session().login("admin");
    const kind = await admin.create("pan.appointment.type", {
        name: `Hasty ${RUN}`, is_published: true, videocall: "discuss", allow_guests: true, max_schedule_days: 60,
    });
    const find = (email) =>
        admin.call(BOOKING, "search_read", [[["email", "=", email], ["type_id", "=", kind]], ["state", "start", "tz", "phone", "contact_name", "token"]], {order: "id"});
    const equal = (got, wanted) => JSON.stringify(got) === JSON.stringify(wanted) || got;

    for (const phone of [false, true]) {
        const width = phone ? 390 : 1440;
        let day = 0;
        const mail = (name) => `${name}-${width}-${RUN}@example.com`;
        const shot = async (page, name) => {
            if (process.env.SHOTS) {
                await page.screenshot({path: `${process.env.SHOTS}/hasty-${name}-${width}.png`, fullPage: true});
            }
        };
        const start = async (u, page = u.page) => {
            await page.goto(`${BASE}/appointments/${kind}`);
            await page.waitForSelector(".o_pan_times .btn");
            // Every scenario its own day, or the last ones find it full
            await page.click(".o_pan_next");
            await u.settle(300);
            await page.locator(".o_pan_day:not([disabled])").nth(day).click();
            await page.waitForSelector(".o_pan_times .btn");
        };
        const toForm = async (u, nth = 0, page = u.page) => {
            await start(u, page);
            await page.locator(".o_pan_times .btn").nth(nth).click();
            await page.waitForSelector(".o_pan_form");
        };
        const fill = async (page, email, name = `Hasty ${RUN}`) => {
            await page.fill("#name", name);
            await page.fill("#email", email);
        };
        const press = (page) => page.click(".o_pan_form button[type=submit]");
        const booked = (page) => page.waitForSelector("h1:has-text('Booked')");
        const book = async (u, email, nth = 0) => {
            await toForm(u, nth);
            await fill(u.page, email);
            await press(u.page);
            await booked(u.page);
        };
        const run = (id, what, test) =>
            check(id, `${what}, ${width}`, async () => {
                day += 1;
                const u = await open(null, {phone});
                try {
                    const result = await test(u, u.page);
                    return result === true && u.errors.length ? u.errors : result;
                } finally {
                    if (process.env.FAILED) {
                        await u.page.screenshot({path: `${process.env.FAILED}/last-${id}-${width}.png`}).catch(() => {});
                    }
                    await u.close();
                }
            });

        await run("S20", "presses Book three times", async (u, page) => {
            const email = mail("twice");
            await toForm(u);
            await fill(page, email);
            await page.evaluate(() => {
                const button = document.querySelector(".o_pan_form button[type=submit]");
                button.click();
                button.click();
                button.form.submit();
            });
            await booked(page);
            return equal((await find(email)).map((b) => b.state), ["booked"]);
        });

        await run("S21", "types nonsense, is told at the field, and keeps what was right", async (u, page) => {
            const email = mail("wrong");
            await toForm(u);
            await page.locator("#name").press("Enter");
            const here = await page.locator(".o_pan_form").count();
            await fill(page, `  ${email.toUpperCase()} `, `Zoë 🎉 ${"x".repeat(200)}`);
            await page.fill("#phone", "no phone");
            await page.fill("#guests", "somebody");
            await press(page);
            await page.waitForSelector("#error_phone");
            await shot(page, "wrong");
            const said = [await page.locator(".invalid-feedback").count(), (await page.inputValue("#name")).startsWith("Zoë 🎉"), await page.inputValue("#phone")];
            await page.fill("#phone", "+32 (2) 555-12.12");
            await page.fill("#guests", "guest@example.com");
            await press(page);
            await booked(page);
            const [one, ...more] = await find(email);
            return equal([here, ...said, one.contact_name.length, one.phone, more.length], [1, 2, true, "no phone", 100, "+32 (2) 555-12.12", 0]);
        });

        await run("S22", "has the same time open in two tabs", async (u, page) => {
            const [first, second] = [mail("tab-one"), mail("tab-two")];
            await toForm(u);
            const other = await u.context.newPage();
            await other.goto(page.url());
            await fill(page, first);
            await fill(other, second);
            await press(page);
            await booked(page);
            await press(other);
            await other.waitForSelector("select[name=start]");
            await shot(other, "taken");
            const kept = await other.inputValue("#email");
            await other.locator(".o_pan_form button[type=submit]").click();
            await booked(other);
            const [a, b] = [await find(first), await find(second)];
            return equal([kept, a.length, b.length, a[0].start !== b[0].start], [second, 1, 1, true]);
        });

        await run("S23", "goes back and forward and reloads after booking", async (u, page) => {
            const email = mail("back");
            await book(u, email);
            await page.reload();
            await booked(page);
            await page.goBack();
            await booked(page);
            await page.goForward().catch(() => {});
            await booked(page);
            return equal((await find(email)).length, 1);
        });

        await run("S24", "presses Book, does not wait, goes to the form again and books again", async (u, page) => {
            const email = mail("impatient");
            await toForm(u);
            const form = page.url();
            await fill(page, email);
            await page.evaluate(() => document.querySelector(".o_pan_form button[type=submit]").click());
            await page.waitForTimeout(30);
            await page.goto(form).catch(() => {});
            await u.settle(1500);
            if (await page.locator(".o_pan_form").count()) {
                await fill(page, email);
                await press(page);
            }
            await booked(page);
            return equal((await find(email)).length, 1);
        });

        await run("S25", "moves in two tabs, and twice in one", async (u, page) => {
            const email = mail("shift");
            await book(u, email, 1);
            const [before] = await find(email);
            await page.click("text=Move");
            await page.waitForSelector(".o_pan_times .btn");
            const choose = async (tab, nth) => {
                await tab.click(".o_pan_next");
                await u.settle(500);
                await tab.locator(".o_pan_day").nth(12 + day).click();
                await tab.locator(".o_pan_times .btn").nth(nth).click();
            };
            const other = await u.context.newPage();
            await other.goto(page.url());
            await other.waitForSelector(".o_pan_times .btn");
            await choose(page, 0);
            await page.evaluate(() => {
                const button = document.querySelector(".o_pan_move button");
                button.click();
                button.click();
            });
            await booked(page);
            const [moved] = await find(email);
            await choose(other, 1);
            await other.click(".o_pan_move button");
            await booked(other);
            const after = await find(email);
            await shot(other, "moved");
            const mails = await admin.count("mail.mail", [["recipient_ids.email", "=", email], ["subject", "=like", "Moved%"]]);
            return equal([after.length, before.start < moved.start, moved.start < after[0].start, mails], [1, true, true, 2]);
        });

        await run("S26", "cancels twice, and moves it in an old tab", async (u, page) => {
            const email = mail("cancel");
            await book(u, email, 2);
            const url = page.url();
            const other = await u.context.newPage();
            await other.goto(`${url.split("?")[0]}/move`);
            await other.waitForSelector(".o_pan_times .btn");
            const third = await u.context.newPage();
            await third.goto(url);
            const cancel = async (tab) => {
                await tab.click("summary");
                await tab.fill("#reason", "No time <b>today</b>");
                await tab.click("details button[type=submit]");
                await tab.waitForSelector("h1:has-text('Cancelled')");
            };
            await cancel(page);
            await cancel(third);
            await other.locator(".o_pan_times .btn").first().click();
            await other.click(".o_pan_move button");
            await other.waitForSelector("h1:has-text('Cancelled')");
            await shot(other, "late");
            const mails = await admin.count("mail.mail", [["recipient_ids.email", "=", email], ["subject", "=like", "Cancelled%"]]);
            await page.click("text=Book Again");
            await page.waitForSelector(".o_pan_times .btn");
            return equal([(await find(email)).map((b) => b.state), mails], [["cancelled"], 1]);
        });

        await run("S27", "taps through months and days without waiting, with a connection that drops", async (u, page) => {
            await start(u);
            await page.evaluate(() => {
                for (const name of ["next", "next", "previous", "next"]) {
                    document.querySelector(`.o_pan_${name}`).click();
                }
            });
            await u.settle();
            await page.locator(".o_pan_day").first().waitFor();
            const one = await page.locator(".o_pan_day[aria-pressed=true]").count();
            await u.context.setOffline(true);
            await page.click(".o_pan_previous");
            await page.locator(".o_pan_failed").waitFor();
            await shot(page, "offline");
            await u.context.setOffline(false);
            await page.click(".o_pan_failed a");
            await page.waitForSelector(".o_pan_times .btn");
            u.errors.length = 0;
            return equal(one, 1);
        });

        await run("S28", "changes the time zone and comes back from the form", async (u, page) => {
            const email = mail("zone");
            await start(u);
            await page.selectOption("select[name=tz]", "Asia/Tokyo");
            await u.settle();
            await page.locator(".o_pan_times .btn").first().click();
            await page.waitForSelector(".o_pan_form");
            await fill(page, email);
            const said = await page.locator(".o_pan_details b").first().innerText();
            await page.click("text=Change the time");
            await page.waitForSelector(".o_pan_times .btn");
            const zone = await page.inputValue("select[name=tz]");
            await page.locator(".o_pan_times .btn").first().click();
            await page.waitForSelector(".o_pan_form");
            const typed = await page.inputValue("#email");
            const again = await page.locator(".o_pan_details b").first().innerText();
            await press(page);
            await booked(page);
            const [one] = await find(email);
            const shown = await page.locator("dl").innerText();
            return equal([zone, typed, said === again, shown.includes(said), one.tz], ["Asia/Tokyo", email, true, true, "Asia/Tokyo"]);
        });

        await run("S29", "changes the address of the page", async (u, page) => {
            const odd = ["start=x", "start=2026-02-31T10:00", "start=1999-01-01T10:00&places=-5&who=999999", "start=9999-01-01T10:00", "start=2030-01-01T10:00&tz=Moon/Base", "places=1e9&tz=%00", "invite=%F0%9F%98%80"];
            const codes = [];
            for (const query of odd) {
                for (const path of [`appointments/${kind}`, `appointments/${kind}/details`]) {
                    codes.push((await page.goto(`${BASE}/${path}?${query}`)).status());
                }
            }
            await page.waitForSelector(".o_pan_times .btn");
            return equal([...new Set(codes)], [200]);
        });
    }
    await quit();
    done();
    process.exit();
})();
