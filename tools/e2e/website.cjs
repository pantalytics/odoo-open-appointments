// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// What pan_appointments_website adds: the switch to publish in the website app, and the block in the website builder.
// Uses the demo data and makes a page, so run it on a database for testing.
//   BASE=http://127.0.0.1:8069 DB=appointments node tools/e2e/website.cjs
//   SHOTS=docs/screens: also writes the screenshots
const {RUN, Session, check, done, open, quit} = require("./lib.cjs");
const TYPE = "pan.appointment.type";

(async () => {
    const admin = await new Session().login("admin");
    const make = (name, published) =>
        admin.create(TYPE, {name: `${name} ${RUN}`, is_published: published, videocall: "discuss"});
    const first = await make("First", true);
    const second = await make("Second", true);
    await make("Secret", false);
    const made = await admin.call("website", "new_page", [], {name: `Block ${RUN}`, ispage: true, template: "website.default_page"});
    const own = made.url.slice(1);
    await admin.call("website.page", "write", [[made.page_id], {is_published: true}]);
    const shot = async (page, name) => {
        if (process.env.SHOTS) {
            await page.screenshot({path: `${process.env.SHOTS}/${name}-${page.viewportSize().width}.png`});
        }
    };

    await check("S10", "the switch on the page of a type publishes it and takes it off", async () => {
        const u = await open("admin");
        const {page} = u;
        const published = () => admin.get(TYPE, first, "is_published");
        await u.go(`odoo/action-website.website_preview?path=/appointments/${first}`);
        const button = page.locator(".o_menu_systray .o_website_publish_container, .o_menu_systray .o_menu_systray_item:has-text('ublished')").first();
        await button.waitFor();
        await u.settle(1500);
        await shot(page, "publish");
        await button.click();
        await u.settle(1500);
        const off = await published();
        const visitor = await new Session().fetch(`/appointments/${first}`);
        await button.click();
        await u.settle(1500);
        const on = await published();
        await u.close();
        return (off === false && visitor.status === 404 && on === true && !u.errors.length) || [off, visitor.status, on, u.errors];
    });

    const arch = async () => {
        const views = await admin.call("ir.ui.view", "search_read", [[["id", "=", made.view_id]], ["arch_db"]]);
        return views.map((v) => v.arch_db).join("\n");
    };
    await check("S11", "the block goes in a page with the types that are chosen", async () => {
        const u = await open("admin");
        const {page} = u;
        await u.go(`odoo/action-website.website_preview?path=/${own}&enable_editor=1`);
        await page.locator(".o-snippets-menu").waitFor({timeout: 60000});
        await u.settle(1500);
        await page.locator(".o_snippet[name='Contact & Forms'] .o_snippet_thumbnail_area, [data-snippet-group=contact_and_forms] .o_snippet_thumbnail_area").first().click();
        const samples = page.frameLocator(".o_add_snippet_dialog iframe").first();
        await samples.locator("[data-snippet=s_pan_appointments]").waitFor();
        await u.settle(1500);
        await shot(page, "block-dialog");
        await samples.locator(".o_snippet_preview_wrap:has([data-snippet=s_pan_appointments])").click();
        const site = page.frameLocator(".o_website_preview iframe:not(.o_ignore_in_tour)");
        const block = site.locator(".s_pan_appointments");
        await block.locator(`text=First ${RUN}`).waitFor();
        const secret = await block.locator(`text=Secret ${RUN}`).count();
        await block.locator("h2").click();
        await u.settle(800);
        await shot(page, "block-edit");
        const choose = async (name) => {
            const toggle = page.locator("[data-label=Types] .o-hb-selectMany2X-toggle");
            const box = page.locator(".o-hb-selectMany2X-dropdown input");
            await toggle.click();
            await box.fill(`${name} ${RUN}`);
            await page.locator(`.o-hb-selectMany2X-dropdown .o_select_menu_item:has-text("${name} ${RUN}")`).click();
            await u.settle(1000);
            // The list may stay open, over the options below it.
            if (await box.isVisible()) {
                await toggle.click();
                await box.waitFor({state: "hidden"});
            }
        };
        await choose("Second");
        const one = [await block.locator(`text=First ${RUN}`).count(), await block.locator("text=Choose a Time").count()];
        await shot(page, "block-one");
        await choose("First");
        await page.locator("[data-label=Layout] .o-hb-select-toggle").click();
        await page.locator(".o-dropdown--menu .o-dropdown-item:has-text('List'), .o-dropdown--menu [data-action-value=list]").last().click();
        await u.settle(1000);
        await shot(page, "block-list");
        await page.locator("button[data-action=save], .o-snippets-top-actions button:has-text('Save')").first().click();
        await page.locator(".o-snippets-menu").waitFor({state: "hidden", timeout: 60000});
        await u.settle(1000);
        const saved = await arch();
        const names = [`First ${RUN}`, `Second ${RUN}`, "30 minutes"].filter((n) => saved.includes(n));
        const ids = saved.match(/data-type-ids="([^"]*)"/)?.[1];
        await u.close();
        const got = [secret, ...one, names, ids, u.errors.length];
        return JSON.stringify(got) === JSON.stringify([0, 0, 1, [], `[${second}, ${first}]`.replace(" ", ""), 0]) || [got, u.errors];
    });

    for (const phone of [false, true]) {
        await check("S12", `a visitor books from the block, ${phone ? 390 : 1440}`, async () => {
            const u = await open(null, {phone});
            const {page} = u;
            await u.go(own);
            const block = page.locator(".s_pan_appointments");
            await block.scrollIntoViewIfNeeded();
            const items = await block.locator(".list-group-item h3").allInnerTexts();
            const wide = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
            await shot(page, "block-visitor");
            await block.locator(`text=First ${RUN}`).click();
            await page.waitForSelector(".o_pan_times .btn");
            await u.close();
            return (items.join() === `Second ${RUN},First ${RUN}` && wide && !u.errors.length) || [items, wide, u.errors];
        });
    }

    await check("S13", "unpublished and deleted types leave the block, and with none left it is gone", async () => {
        await admin.call(TYPE, "write", [[second], {is_published: false}]);
        const u = await open(null);
        const block = u.page.locator(".s_pan_appointments");
        await u.go(own);
        const left = [await block.locator(`text=Second ${RUN}`).count(), await block.locator(`text=First ${RUN}`).count()];
        await admin.call(TYPE, "unlink", [[first]]);
        await u.go(own);
        const visible = await block.isVisible();
        await admin.call(TYPE, "write", [[second], {is_published: true}]);
        await u.close();
        return (left.join() === "0,1" && !visible && !u.errors.length) || [left, visible, u.errors];
    });
    await check("R15", "a captcha that refuses keeps what was typed", async () => {
        const set = (key, value) => admin.call("ir.config_parameter", "set_param", [key, value]);
        // The script of Google is a stand-in, and with this secret nobody gets through
        await set("recaptcha_public_key", "stand-in");
        await set("recaptcha_private_key", "stand-in");
        const u = await open(null, {phone: true});
        try {
            const {page} = u;
            let asked = 0;
            await u.context.route(/recaptcha\/api\.js/, (route) => {
                asked += 1;
                return route.fulfill({
                    contentType: "text/javascript",
                    body: "window.grecaptcha = {ready: (f) => f(), execute: async () => 'stand-in'};",
                });
            });
            await u.go(`appointments/${second}`);
            await page.locator(".o_pan_times .btn").first().click();
            await page.fill("#name", "Carla");
            await page.fill("#email", `robot-${RUN}@example.com`);
            await page.click(".o_pan_form button[type=submit]");
            await page.locator("text=The check against robots did not work").waitFor({timeout: 30000});
            await shot(page, "captcha");
            const bookings = await admin.count("pan.appointment.booking", [["email", "=", `robot-${RUN}@example.com`]]);
            return (asked && !bookings && (await page.inputValue("#name")) === "Carla") || [asked, bookings];
        } finally {
            await set("recaptcha_public_key", false);
            await set("recaptcha_private_key", false);
            await u.close();
        }
    });
    await quit();
    done();
    process.exit();
})();
