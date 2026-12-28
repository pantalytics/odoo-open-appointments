// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import {beforeEach, expect, test} from "@odoo/hoot";
import {hover, pointerDown, pointerUp, queryAllTexts, queryRect} from "@odoo/hoot-dom";
import {animationFrame, mockDate, mockTimeZone} from "@odoo/hoot-mock";
import {
    contains,
    defineModels,
    defineParams,
    fields,
    mockService,
    models,
    mountView,
    onRpc,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";
import {defineMailModels} from "@mail/../tests/mail_test_helpers";
import {user} from "@web/core/user";

class Person extends models.Model {
    _name = "person";
    name = fields.Char();
    _records = [
        {id: 1, name: "Ann"},
        {id: 2, name: "Bob"},
    ];
}

class Resource extends models.Model {
    _name = "pan.appointment.resource";
    name = fields.Char();
    _records = [
        {id: 1, name: "Two"},
        {id: 2, name: "Four"},
        {id: 3, name: "Eight"},
    ];
}

const STATES = [
    ["request", "To Confirm"],
    ["booked", "Booked"],
    ["attended", "Attended"],
    ["no_show", "No Show"],
    ["cancelled", "Cancelled"],
];

class Booking extends models.Model {
    _name = "pan.appointment.booking";
    contact_name = fields.Char();
    user_id = fields.Many2one({relation: "person"});
    resource_ids = fields.Many2many({relation: "pan.appointment.resource"});
    start = fields.Datetime();
    stop = fields.Datetime();
    state = fields.Selection({selection: STATES});
    warning = fields.Text();
    _records = [
        {id: 1, contact_name: "Carla", user_id: 1, resource_ids: [1], start: "2026-12-22 10:00:00", stop: "2026-12-22 11:00:00", state: "request"},
        {id: 2, contact_name: "Dirk", user_id: 1, resource_ids: [1, 2], start: "2026-12-22 12:00:00", stop: "2026-12-22 14:00:00", state: "booked"},
        {id: 3, contact_name: "Eva", user_id: 2, resource_ids: [3], start: "2026-12-22 10:00:00", stop: "2026-12-22 12:00:00", state: "attended"},
        {id: 4, contact_name: "Femke", user_id: 2, resource_ids: [3], start: "2026-12-22 14:00:00", stop: "2026-12-22 16:00:00", state: "no_show"},
        {id: 5, contact_name: "Gijs", user_id: 2, resource_ids: [3], start: "2026-12-22 18:00:00", stop: "2026-12-22 20:00:00", state: "cancelled"},
    ];
    _views = {
        form: `<form><field name="contact_name"/><field name="user_id"/><field name="resource_ids" widget="many2many_tags"/><field name="start"/><field name="stop"/></form>`,
        search: `<search/>`,
    };

    pan_gantt_write(ids, vals) {
        return this.write(ids, vals);
    }
}

defineMailModels();
defineModels([Person, Resource, Booking]);
defineParams({lang_parameters: {week_start: 1, time_format: "%H:%M:%S"}});

let writes;
beforeEach(() => {
    writes = [];
    mockDate("2026-12-22 09:10:00");
    mockTimeZone(0);
    patchWithCleanup(user, {hasGroup: async () => true});
    onRpc("pan_gantt_load", function ({args}) {
        const [domain, names, start, stop, groupBy, period] = args;
        const model = {user_id: "person", resource_ids: "pan.appointment.resource"}[groupBy[0]];
        const rows = model && this.env[model].search_read([], ["name"]).map(({id, name}) => ({id, name}));
        const records = this.env["pan.appointment.booking"].search_read(
            [...domain, [start, "<", period.stop], [stop, ">", period.start]],
            names
        );
        return {
            records,
            count: records.length,
            rows,
            info: {1: {capacity: 11}},
            marks: [],
            names: {resource_ids: {1: "Two", 2: "Four", 3: "Eight"}},
        };
    });
    onRpc("pan_gantt_write", ({args}) => {
        writes.push(args[1]);
    });
});

const hidden = ["state", "user_id", "resource_ids", "start", "stop"]
    .map((name) => `<field name="${name}" invisible="1"/>`)
    .join("");
const mount = (attributes = `default_group_by="resource_ids" swap="resource_ids"`, options = {}) =>
    mountView({
        type: "pan_gantt",
        resModel: "pan.appointment.booking",
        searchViewId: false,
        arch: `<pan_gantt js_class="pan_appointment_timeline" date_start="start" date_stop="stop" default_scale="day"
            label_fields="contact_name" dashed="state == 'request'" readonly="state not in ('request', 'booked')"
            delete="0" ${attributes}><field name="contact_name"/>${hidden}</pan_gantt>`,
        ...options,
    });

const bar = (id) => `.o_pan_gantt_bar[data-id="${id}"]`;
const cells = (row) => `.o_pan_gantt_row:eq(${row}) .o_pan_gantt_cells`;
const at = (row, hour) => {
    const {width, height} = queryRect(cells(row));
    return {relative: true, position: {x: (width * hour) / 24, y: height / 2}};
};
const drag = async (from, fromPosition, row, hour) => {
    await pointerDown(from, fromPosition);
    await hover(cells(row), at(row, hour - 0.2));
    await hover(cells(row), at(row, hour));
    await pointerUp(cells(row), at(row, hour));
    await animationFrame();
    await animationFrame();
};
/** Takes a bar in the middle of its first hour and lets it go with its start there. */
const move = (id, row, hour) => {
    const target = `${bar(id)}:first`;
    const hourWidth = queryRect(cells(0)).width / 24;
    return drag(target, {relative: true, position: {x: hourWidth / 2, y: 10}}, row, hour + 0.5);
};
const openDialogs = () => {
    const opened = [];
    mockService("dialog", {
        add: (component, props) => {
            opened.push(props);
            return () => {};
        },
    });
    return opened;
};

test.tags("desktop");
test("every status has a color and is said in words", async () => {
    await mount();
    expect(`${bar(1)}:first`).toHaveClass(["o_pan_gantt_color_3", "o_pan_gantt_bar_dashed"]);
    expect(`${bar(2)}:first`).toHaveClass("o_pan_gantt_color_4");
    expect(bar(3)).toHaveClass("o_pan_gantt_color_10");
    expect(bar(4)).toHaveClass("o_pan_gantt_color_1");
    expect(bar(5)).toHaveClass("o_pan_gantt_color_0");
    expect(bar(4)).toHaveAttribute("aria-label", /No Show/);
    expect(queryAllTexts(".o_pan_appointment_legend span")).toEqual(STATES.map(([, name]) => name));
    expect(bar(2)).toHaveCount(2);
});

test.tags("desktop");
test("dropped on another table: that one instead, and the other one stays", async () => {
    await mount();
    await move(2, 2, 13);
    expect(writes).toEqual([
        {start: "2026-12-22 13:00:00", stop: "2026-12-22 15:00:00", resource_ids: [[3, 1], [4, 3]]},
    ]);
});

test.tags("desktop");
test("dropped on a table that is in it already: only the time", async () => {
    await mount();
    await move(2, 1, 13);
    expect(writes).toEqual([{start: "2026-12-22 13:00:00", stop: "2026-12-22 15:00:00"}]);
});

test.tags("desktop");
test("a drag to another status changes only the time", async () => {
    await mount(`default_group_by="state"`);
    const row = queryAllTexts(".o_pan_gantt_name").indexOf("Booked");
    await move(1, row, 11);
    expect(writes).toEqual([{start: "2026-12-22 11:00:00", stop: "2026-12-22 12:00:00"}]);
});

test.tags("desktop");
test("what a customer could not book is told", async () => {
    Booking._records[0].warning = "There is room for 2 people.";
    await mount();
    await move(1, 0, 14);
    expect(".o_notification").toHaveText("There is room for 2 people.");
});

test.tags("desktop");
test("what is over is not dragged, and letting go is not a click", async () => {
    const opened = openDialogs();
    await mount();
    await move(5, 2, 21);
    expect(writes).toEqual([]);
    expect(opened).toHaveLength(0);
});

test.tags("desktop");
test("a click is the half hour, and the type says how long", async () => {
    const opened = openDialogs();
    await mount(`default_group_by="user_id"`);
    await contains(cells(0)).click(at(0, 16.7));
    expect(opened).toHaveLength(1);
    const {context} = opened[0];
    expect(context.default_start).toBe("2026-12-22 16:30:00");
    expect(context.default_user_id).toBe(1);
    expect("default_stop" in context).toBe(false);
});

test.tags("desktop");
test("a stretch of a table: an appointment or closed", async () => {
    const opened = openDialogs();
    const actions = [];
    mockService("action", {doAction: (name, options) => actions.push([name, options.additionalContext])});
    await mount();
    await drag(cells(0), at(0, 16.05), 0, 17.95);
    expect(opened).toHaveLength(1);
    opened[0].confirm();
    expect(opened[1].context.default_start).toBe("2026-12-22 16:00:00");
    expect(opened[1].context.default_stop).toBe("2026-12-22 18:00:00");
    opened[0].cancel();
    expect(actions).toEqual([
        [
            "pan_appointments.close_action",
            {
                default_resource_ids: [[6, 0, [1]]],
                default_start: "2026-12-22 16:00:00",
                default_stop: "2026-12-22 18:00:00",
            },
        ],
    ]);
});

test.tags("desktop");
test("who may not close gets the form at once", async () => {
    patchWithCleanup(user, {hasGroup: async () => false});
    const opened = openDialogs();
    await mount();
    await drag(cells(0), at(0, 16.05), 0, 17.95);
    expect(opened).toHaveLength(1);
    expect(opened[0].context.default_resource_ids).not.toBe(undefined);
});

test.tags("desktop");
test("next, pressed quickly, goes as many days", async () => {
    await mount();
    for (let i = 0; i < 4; i++) {
        document.querySelector(".o_pan_gantt_next").click();
    }
    await animationFrame();
    await animationFrame();
    expect(".o_pan_gantt_title").toHaveText(/26/);
});

test("New is the next half hour", async () => {
    const opened = openDialogs();
    await mount();
    await contains(".o_pan_gantt_new").click();
    expect(opened[0].context.default_start).toBe("2026-12-22 09:30:00");
    expect(bar(2)).toHaveCount(2);
});
