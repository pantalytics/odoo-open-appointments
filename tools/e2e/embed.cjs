// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// Booking in a frame on another website: a page on http://localhost:SITE that frames BASE on 127.0.0.1, which to a browser
// is another site. Uses the demo data and makes bookings.
//   BASE=http://127.0.0.1:8069 DB=appointments SITE=8070 node tools/e2e/embed.cjs
//   SHOTS=docs/screens: also writes the screenshots
const http = require("http");
const {chromium} = require("playwright");
const {BASE, RUN, Session, check, done, open, quit} = require("./lib.cjs");

const PORT = Number(process.env.SITE || 8070);
const pages = {};
const site = http.createServer((req, res) => {
    const body = pages[req.url.split("?")[0]];
    res.writeHead(body ? 200 : 404, {"content-type": "text/html; charset=utf-8"});
    res.end(body || "");
});

(async () => {
    await Promise.all([new Promise((ok) => site.listen(PORT, ok))]);
    const admin = await new Session().login("admin");
    const intro = await admin.ref("pan_appointments.demo_type_intro");
    const wrap = (html) =>
        `<!DOCTYPE html><meta name="viewport" content="width=device-width"><body style="margin:0;font-family:sans-serif">
        <h1 style="padding:16px">Our company</h1><p style="padding:0 16px">Book a talk with us.</p>${html}<p id="below" style="padding:16px">Below</p>
        <script>window.heard = []; addEventListener("message", (e) => heard.push(e.data));</script>`;
    const link = async (sites) => {
        const id = await admin.create("pan.appointment.invite", {type_ids: [[6, 0, [intro]]], embed_sites: sites});
        return (await admin.call("pan.appointment.invite", "read", [[id], ["embed_html", "short_code"]]))[0];
    };
    const mine = await link(`http://localhost:${PORT}`);
    const other = await link("https://www.example.com");
    pages["/mine"] = wrap(mine.embed_html);
    pages["/other"] = wrap(other.embed_html);
    pages["/list"] = wrap(`<iframe src="${BASE}/appointments" style="width:100%;height:600px"></iframe>`);
    pages["/login"] = wrap(`<iframe src="${BASE}/book/${mine.short_code}" style="width:100%;height:600px"></iframe>`);
    const url = (path) => `http://localhost:${PORT}${path}`;
    const count = (email) => admin.count("pan.appointment.booking", [["email", "=", email]]);

    // blocked: the browser gives a frame no cookies and no storage at all, as Safari and Firefox do
    const visit = async ({phone = false, blocked = false} = {}) => {
        const args = blocked ? ["--test-third-party-cookie-phaseout"] : [];
        const browser = await chromium.launch({args});
        const size = phone ? {width: 390, height: 844} : {width: 1440, height: 900};
        const context = await browser.newContext({viewport: size, hasTouch: phone, isMobile: phone, timezoneId: "Europe/Amsterdam"});
        const page = await context.newPage();
        const errors = [];
        page.on("pageerror", (error) => errors.push(String(error).slice(0, 200)));
        page.on("console", (line) => line.type() === "error" && errors.push(line.text().slice(0, 200)));
        page.setDefaultTimeout(20000);
        return {browser, context, page, errors};
    };
    const shot = async (page, name) => {
        if (process.env.SHOTS) {
            const width = page.viewportSize().width;
            await page.screenshot({path: `${process.env.SHOTS}/${name}-${width}.png`, fullPage: true});
        }
    };

    for (const [phone, blocked] of [[false, false], [true, false], [true, true]]) {
        const width = `${phone ? 390 : 1440}${blocked ? ", all storage blocked" : ""}`;
        await check("S01", `a customer books in a frame on another website, ${width}`, async () => {
            const email = `frame-${phone}-${blocked}-${RUN}@example.com`;
            const {browser, context, page, errors} = await visit({phone, blocked});
            await page.goto(url("/mine"));
            const frame = page.frameLocator("iframe");
            const height = () => page.evaluate(() => document.querySelector("iframe").offsetHeight);
            // Everything is in the frame: nothing in it scrolls
            const whole = async () => {
                await page.waitForTimeout(600);
                const inside = page.frames()[1];
                const cut = await inside.evaluate(() => document.documentElement.scrollHeight - window.innerHeight);
                return cut <= 1 || `${cut} cut off of ${await height()}`;
            };
            await frame.locator(".o_pan_times .btn").last().click();
            const picked = await whole();
            await shot(page, "frame-time");
            await frame.locator(".o_pan_person:not(.d-none)").first().click();
            await frame.locator("#name").fill(`Fay ${RUN}`);
            const seen = await page.evaluate(() => document.querySelector("iframe").getBoundingClientRect().top >= -1);
            await frame.locator("#email").fill(email);
            await frame.locator("select[id^=question]").selectOption({index: 1});
            const form = await whole();
            await shot(page, "frame-form");
            await frame.locator("button[type=submit]").click();
            await frame.locator("h1:has-text('Booked')").waitFor();
            const booked = await whole();
            await shot(page, "frame-booked");
            const cookies = (await context.cookies(BASE)).filter((c) => c.name === "session_id").length;
            const heard = await page.evaluate(() => heard.every((d) => Object.keys(d).join() === "pan_appointments_height") && heard.length > 0);
            // In a window of its own, where it can be cancelled
            const [own] = await Promise.all([context.waitForEvent("page"), frame.locator("text=Move or Cancel").click()]);
            await own.locator("summary").click();
            await own.locator("details button[type=submit]").click();
            await own.locator("h1:has-text('Cancelled')").waitFor();
            const got = [picked, form, booked, seen, cookies, heard, await count(email), errors.length];
            await browser.close();
            return JSON.stringify(got) === JSON.stringify([true, true, true, true, 0, true, 1, 0]) || [got, errors];
        });
    }

    await check("S02", "back after booking in a frame shows the booking", async () => {
        const email = `back-${RUN}@example.com`;
        const {browser, page} = await visit();
        await page.goto(url("/mine"));
        const frame = page.frameLocator("iframe");
        await frame.locator(".o_pan_times .btn").last().click();
        await frame.locator(".o_pan_person:not(.d-none)").first().click();
        await frame.locator("#name").fill(`Back ${RUN}`);
        await frame.locator("#email").fill(email);
        await frame.locator("select[id^=question]").selectOption({index: 1});
        await frame.locator("button[type=submit]").click();
        await frame.locator("h1:has-text('Booked')").waitFor();
        await page.evaluate(() => history.back());
        await page.waitForTimeout(3000);
        const again = await frame.locator("h1:has-text('Booked')").count();
        await browser.close();
        return (again === 1 && (await count(email)) === 1) || [again, await count(email)];
    });

    for (const [path, what] of [["/other", "a website that is not on the link"], ["/list", "the page with all appointments"], ["/login", "a link without embed"]]) {
        await check("S03", `not in a frame: ${what}`, async () => {
            const {browser, page, errors} = await visit();
            await page.goto(url(path));
            await page.waitForTimeout(1500);
            const inside = await page.frames()[1].evaluate(() => document.querySelectorAll(".o_pan_appointments").length).catch(() => 0);
            await browser.close();
            return (inside === 0 && errors.some((e) => e.includes("frame"))) || [inside, errors];
        });
    }

    for (const phone of [false, true]) {
        await check("S04", `the HTML to copy is on the Share screen, ${phone ? 390 : 1440}`, async () => {
            const u = await open("admin", {phone});
            const {page} = u;
            await u.go(`odoo/action-pan_appointments.type_action/${intro}`);
            await page.locator("button[name=action_share]").first().click();
            await u.dialog().locator("[name=embed_sites] input").fill(`${phone ? "phone" : "www"}-${RUN}.example.com`);
            await u.dialog().locator("[name=embed_sites] input").press("Tab");
            await u.settle();
            await shot(page, "share-site");
            await u.dialog().locator("button[name=action_get_html]").click();
            await u.dialog().locator("[name=embed_html]").waitFor();
            await u.settle();
            await shot(page, "share");
            const text = await u.dialog().locator("[name=embed_html]").innerText();
            await u.dialog().locator("button:has-text('Close')").click();
            await u.close();
            return (text.includes("<iframe") && !u.errors.length) || [text, u.errors];
        });
    }
    await quit();
    site.close();
    done();
    process.exit();
})();
