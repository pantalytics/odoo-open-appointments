// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
// Opportunities and applicants, the analysis and the copies, in a browser. For a database for testing with the demo data and
// pan_appointments_crm and pan_appointments_hr_recruitment. The numbers are the ones in docs/SCENARIOS.md.
//   BASE=http://127.0.0.1:8069 DB=appointments node tools/e2e/crm.cjs
const {RUN, Session, check, done, open, quit} = require("./lib.cjs");
const BOOKING = "pan.appointment.booking";

const shot = async (page, name, options = {}) => {
    if (process.env.SHOTS) {
        const width = page.viewportSize().width;
        await page.screenshot({path: `${process.env.SHOTS}/${name}-${width}.png`, ...options});
    }
};
const same = (got, wanted, errors) => JSON.stringify(got) === JSON.stringify(wanted) || [got, errors];

(async () => {
    const admin = await new Session().login("admin");
    const uid = (await admin.json("/web/session/get_session_info", {})).uid;
    const one = (model, domain, fields) => admin.call(model, "search_read", [domain, fields]).then((rows) => rows[0]);
    const kind = await admin.create("pan.appointment.type", {
        slot_ids: [1, 2, 3, 4, 5, 6, 7].map((day) => [0, 0, {weekday: String(day), start_hour: 0, end_hour: 24}]),
        respect_working_hours: false,
        name: `Kitchen ${RUN}`, is_published: true, user_ids: [[6, 0, [uid]]], tz: "Europe/Amsterdam",
        question_ids: [[0, 0, {name: `Which style ${RUN}?`, question_type: "radio", answer_ids: [[0, 0, {name: "Modern"}], [0, 0, {name: "Classic"}]]}]],
    });
    // As a visitor: the last time of the day, so that they do not get in each other's way.
    const book = async (path, email, phone = false) => {
        const u = await open(null, {phone});
        const {page} = u;
        await u.go(path);
        await page.waitForSelector(".o_pan_times .btn");
        await page.locator(".o_pan_times .btn").last().click();
        await page.locator(".o_pan_form, .o_pan_person:not(.d-none)").first().waitFor();
        if (!(await page.locator(".o_pan_form").count())) {
            await page.locator(".o_pan_person:not(.d-none)").first().click();
        }
        await page.fill("#name", `Kim ${RUN}`);
        await page.fill("#email", email);
        const radio = page.locator(".o_pan_form input[type=radio]");
        if (await radio.count()) {
            await radio.first().check();
        }
        const text = await page.textContent("body");
        await page.click(".o_pan_form button[type=submit]");
        await page.waitForSelector("h1:has-text('Booked')");
        const errors = u.errors.slice();
        await u.close();
        return {text, errors};
    };

    await check("E41", "switch it on, with somebody who gets a copy; a booking is an opportunity", async () => {
        const desk = await admin.create("res.partner", {name: `Desk ${RUN}`, email: `desk-${RUN}@example.com`});
        const u = await open("admin");
        const {page} = u;
        await u.go(`odoo/action-pan_appointments.type_action/${kind}`);
        await page.click(".o_notebook .nav-link:has-text('Booking')");
        await page.check("[name=create_opportunity] input");
        await page.fill("[name=cc_partner_ids] input", `Desk ${RUN}`);
        await page.click(`.o-autocomplete--dropdown-item:has-text('Desk ${RUN}')`);
        await page.waitForSelector(`[name=cc_partner_ids] .o_tag:has-text('Desk ${RUN}')`);
        await u.settle();
        const asked = await page.locator(".o_popover:visible").count();
        await page.locator("[name=create_opportunity]").scrollIntoViewIfNeeded();
        await shot(page, "type");
        await page.click(".o_form_button_save");
        await u.settle();
        const errors = u.errors.slice();
        await u.close();
        await book(`appointments/${kind}`, `kim-${RUN}@example.com`);
        const b = await one(BOOKING, [["email", "=", `kim-${RUN}@example.com`]], ["opportunity_id"]);
        const lead = await one("crm.lead", [["id", "=", b.opportunity_id[0]]], ["name", "user_id", "description"]);
        const mails = await admin.count("mail.mail", [["recipient_ids", "in", [desk]]]);
        return same([lead.name, lead.user_id[0], lead.description.includes("Modern"), mails, asked, errors.length], [`Kim ${RUN}, Kitchen ${RUN}`, uid, true, 1, 0, 0], errors);
    });

    let lead = 0;
    for (const phone of [false, true]) {
        await check("E42", `share times from an opportunity, ${phone ? 390 : 1440} wide`, async () => {
            const partner = await admin.create("res.partner", {name: `Robin ${RUN}`, email: `robin-${phone}-${RUN}@example.com`});
            lead = await admin.create("crm.lead", {name: `Big deal ${RUN}`, type: "opportunity", partner_id: partner, user_id: uid});
            const u = await open("admin", {phone});
            const {page} = u;
            await u.go(`odoo/action-crm.crm_lead_action_pipeline/${lead}`);
            if (phone) {
                await page.locator(".o_form_statusbar button:not(:has-text('Won'))").first().click();
                await u.settle();
                await shot(page, "lead-buttons");
            }
            await page.locator("button:has-text('Share Times'):visible").first().click();
            await page.waitForSelector(".modal [name=type_ids]");
            if (phone) {
                await page.click(".modal [name=type_ids] input");
                await page.locator(`.modal .o_kanban_record:has-text('Kitchen ${RUN}'), .modal .o_data_row:has-text('Kitchen ${RUN}')`).first().click();
                await shot(page, "choose");
            } else {
                await page.fill(".modal [name=type_ids] input", `Kitchen ${RUN}`);
                await page.click(`.o-autocomplete--dropdown-item:has-text('Kitchen ${RUN}')`);
            }
            await page.waitForSelector(`.modal .o_tag:has-text('Kitchen ${RUN}')`);
            await u.settle();
            await shot(page, "share");
            await page.click(".modal button[name=action_share]");
            await page.waitForSelector(".modal [name=url]");
            await u.settle();
            await shot(page, "link");
            const link = await one("pan.appointment.invite", [["opportunity_id", "=", lead]], ["url"]);
            const before = await admin.count("crm.lead", []);
            const visit = await book(new URL(link.url).pathname.slice(1), `robin-${phone}-${RUN}@example.com`, phone);
            const b = await one(BOOKING, [["email", "=", `robin-${phone}-${RUN}@example.com`]], ["opportunity_id"]);
            await u.go(`odoo/action-crm.crm_lead_action_pipeline/${lead}`);
            await page.locator(".o-mail-Message:has-text('Booked')").first().waitFor();
            await shot(page, "lead", {fullPage: true});
            const got = [b.opportunity_id[0] === lead, (await admin.count("crm.lead", [])) - before, visit.text.includes("Big deal"), u.errors.length + visit.errors.length];
            await u.close();
            return same(got, [true, 0, false, 0], [u.errors, visit.errors]);
        });
    }

    await check("E43", "share a few chosen times", async () => {
        const u = await open("admin");
        const {page} = u;
        await u.go(`odoo/action-crm.crm_lead_action_pipeline/${lead}`);
        await page.click("button:has-text('Share Times')");
        await page.click(".modal label:has-text('Chosen Times')");
        await page.fill(".modal [name=name] input", `Visit ${RUN}`);
        const day = (n) => new Date(Date.now() + n * 864e5).toISOString().slice(5, 10).replace("-", "/") + "/" + new Date(Date.now() + n * 864e5).getFullYear();
        const far = 40 + (Date.now() % 2000);
        for (const n of [far, far + 1]) {
            await page.click(".modal .o_field_x2many_list_row_add a");
            await page.fill(".modal .o_selected_row [name=start] input", `${day(n)} 10:00:00`);
            await page.keyboard.press("Tab");
        }
        await shot(page, "times");
        await page.click(".modal button[name=action_share]");
        await page.waitForSelector(".modal [name=url]");
        const type = await one("pan.appointment.type", [["name", "=", `Visit ${RUN}`]], ["slot_ids", "is_published"]);
        const link = await one("pan.appointment.invite", [["type_ids", "in", [type.id]]], ["url", "opportunity_id"]);
        const visit = await book(new URL(link.url).pathname.slice(1), `visit-${RUN}@example.com`);
        const b = await one(BOOKING, [["email", "=", `visit-${RUN}@example.com`]], ["opportunity_id"]);
        const got = [type.slot_ids.length, type.is_published, link.opportunity_id[0] === lead, b.opportunity_id[0] === lead, u.errors.length + visit.errors.length];
        await u.close();
        return same(got, [2, false, true, true, 0], [u.errors, visit.errors]);
    });

    for (const phone of [false, true]) {
        await check("E44", `the analysis of appointments and answers, ${phone ? 390 : 1440} wide`, async () => {
            const u = await open("admin", {phone});
            const {page} = u;
            await u.go("odoo/appointments-analysis");
            await page.waitForSelector(".o_graph_renderer canvas");
            await shot(page, "report-graph");
            const view = async (name) => {
                if (phone) {
                    await page.click(".o_cp_switch_buttons .dropdown-toggle");
                    await page.click(`.o-dropdown--menu .dropdown-item:has-text('${name}')`);
                } else {
                    await page.click(`.o_switch_view.o_${name.toLowerCase()}`);
                }
            };
            await view("Pivot");
            await page.waitForSelector(`.o_pivot tbody th:has-text('Kitchen ${RUN}')`);
            await shot(page, "report-pivot");
            const pivot = await page.textContent(".o_pivot table");
            await view("List");
            await page.waitForSelector(".o_list_table");
            await shot(page, "report-list");
            await page.locator(".o_data_row .o_data_cell").first().click();
            await page.waitForSelector(".o_form_view [name=partner_id]");
            await u.go("odoo/appointments-answers");
            await page.waitForSelector(".o_graph_renderer canvas");
            await shot(page, "answers-graph");
            await view("Pivot");
            await page.waitForSelector(".o_pivot table");
            await shot(page, "answers-pivot");
            const got = [pivot.includes(`Kitchen ${RUN}`), pivot.includes("Booked Days Ahead"), u.errors.length];
            await u.close();
            return same(got, [true, true, 0], u.errors);
        });
    }

    await check("E45", "share times with an applicant", async () => {
        const applicant = await admin.create("hr.applicant", {partner_name: `Sam ${RUN}`, email_from: `sam-${RUN}@example.com`});
        const u = await open("admin");
        const {page} = u;
        await u.go(`odoo/action-hr_recruitment.crm_case_categ0_act_job/${applicant}`);
        await page.click("button:has-text('Share Times')");
        await page.fill(".modal [name=type_ids] input", `Kitchen ${RUN}`);
        await page.click(`.o-autocomplete--dropdown-item:has-text('Kitchen ${RUN}')`);
        await shot(page, "applicant-share");
        await page.click(".modal button[name=action_share]");
        await page.waitForSelector(".modal [name=url]");
        const link = await one("pan.appointment.invite", [["applicant_id", "=", applicant]], ["url"]);
        const visit = await book(new URL(link.url).pathname.slice(1), `sam-${RUN}@example.com`);
        const b = await one(BOOKING, [["email", "=", `sam-${RUN}@example.com`]], ["applicant_id", "opportunity_id"]);
        await u.go(`odoo/action-hr_recruitment.crm_case_categ0_act_job/${applicant}`);
        await page.locator(".o-mail-Message:has-text('Booked')").first().waitFor();
        await shot(page, "applicant", {fullPage: true});
        const got = [b.applicant_id[0] === applicant, b.opportunity_id, await page.locator(".o-mail-Message:has-text('Booked')").count(), u.errors.length + visit.errors.length];
        await u.close();
        return same(got, [true, false, 1, 0], [u.errors, visit.errors]);
    });

    await quit();
    done();
})();
