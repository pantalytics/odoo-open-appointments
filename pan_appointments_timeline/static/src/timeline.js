// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import {ConfirmationDialog} from "@web/core/confirmation_dialog/confirmation_dialog";
import {FormViewDialog} from "@web/views/view_dialogs/form_view_dialog";
import {PanGanttController} from "@pan_web_gantt/pan_gantt_controller";
import {PanGanttModel} from "@pan_web_gantt/pan_gantt_model";
import {PanGanttRenderer} from "@pan_web_gantt/pan_gantt_renderer";
import {HOUR, toMoment} from "@pan_web_gantt/pan_gantt_scales";
import {panGanttView} from "@pan_web_gantt/pan_gantt_view";
import {_t} from "@web/core/l10n/translation";
import {formatFloatTime} from "@web/views/fields/formatters";
import {onWillStart, useExternalListener} from "@odoo/owl";
import {registry} from "@web/core/registry";
import {serializeDateTime} from "@web/core/l10n/dates";
import {user} from "@web/core/user";

const {DateTime} = luxon;

// Of Odoo's twelve colors
const COLORS = {request: 3, booked: 4, attended: 10, no_show: 1, cancelled: 0};
// What a row can stand for that a drag may change. Not the status: only a button cancels
const WHO = ["user_id", "resource_ids"];

const atHour = (ms, hour) => DateTime.fromMillis(ms).startOf("day").set({hour}).toMillis();

export class AppointmentTimelineModel extends PanGanttModel {
    static services = ["notification"];

    setup(params, {notification}) {
        super.setup(...arguments);
        this.notification = notification;
    }

    /** Another day or scale while the last one is on its way: only the last answer counts, so it has both. */
    async load(params = {}) {
        const asked = {...this.asked};
        for (const key of ["scale", "date"].filter((name) => params[name])) {
            asked[key] = params[key];
        }
        this.asked = asked;
        try {
            await super.load({...params, ...asked});
        } finally {
            if (this.asked === asked) {
                this.asked = null;
            }
        }
    }

    getColor(record) {
        return COLORS[record.raw.state] ?? 0;
    }

    canDropOn(from, to) {
        const changed = to.path.filter(({value}, level) => value !== from.path[level].value);
        const known = changed.every(({name, value}) => WHO.includes(name) && value);
        return known && super.canDropOn(from, to);
    }

    /** Tables that are combined: dropped on one that is in it already, only the time changes. */
    changes(record, drop) {
        const values = super.changes(record, drop);
        if (values.resource_ids) {
            const {resource_ids: id} = this.swapValues(drop.to);
            if (record.raw.resource_ids.includes(id)) {
                delete values.resource_ids;
            }
        }
        return values;
    }

    /** What a customer could not book and a colleague can is told, as the form does. */
    async save(record) {
        await super.save(...arguments);
        const {resModel, context} = this.meta;
        const [now] = await this.orm.read(resModel, [record.id], ["warning", "state"], {context});
        if (now?.warning && ["request", "booked"].includes(now.state)) {
            this.notification.add(now.warning, {type: "warning"});
        }
    }
}

export class AppointmentTimelineRenderer extends PanGanttRenderer {
    setup() {
        super.setup();
        const remember = ({target}) => (this.pressed = target.closest?.(".o_pan_gantt_bar"));
        useExternalListener(window, "pointerdown", remember, {capture: true});
    }

    /** Pressed on what cannot be dragged and let go next to it: a click for the browser, not for a new appointment. */
    onClick(ev) {
        if (this.pressed && !ev.target.closest(".o_pan_gantt_bar")) {
            return;
        }
        return super.onClick(ev);
    }

    onDrop(drop) {
        if (drop.mode === "create") {
            return this.props.onCreate(drop.row, drop.start, drop.stop, true);
        }
        return super.onDrop(drop);
    }

    /** A click is a start: on the half hour of a day, in a week the morning or the afternoon. */
    createAt(row, position) {
        const {columns, scale, meta} = this.model;
        let start = toMoment(columns, Math.floor(position * 2) / 2);
        if (scale !== "day") {
            const isLater = scale === "week" && position % 1 >= 0.5;
            start = atHour(start, isLater ? 13 : meta.dayStart);
        }
        this.props.onCreate(row, start, start + HOUR);
    }

    /** Hours as 1:30 and 11:00: next to a number of people 11 could be anything. */
    formatAmount(value) {
        return formatFloatTime(value, {noLeadingZeroHour: true});
    }

    formatTotal(value) {
        return value && this.model.scale !== "month" ? this.formatAmount(value) : super.formatTotal(value);
    }

    /** The status in words as well, for who does not see the color. */
    look(bar) {
        const isNew = !bar.look;
        const look = super.look(bar);
        if (isNew) {
            look.aria += `, ${this.model.formatValue("state", bar.record.raw.state)}`;
        }
        return look;
    }
}

export class AppointmentTimelineController extends PanGanttController {
    static template = "pan_appointments_timeline.Controller";

    setup() {
        super.setup();
        onWillStart(async () => {
            this.canClose = await user.hasGroup("pan_appointments.group_manager");
        });
    }

    /** Pressed quickly it goes as many days: from the day that is asked for, not the one that is on the screen. */
    move(step) {
        const {date, scale} = {...this.model, ...this.model.asked};
        return this.model.load({date: date.plus({[`${scale}s`]: step})});
    }

    get legend() {
        return this.props.fields.state.selection.map(([state, name]) => ({name, color: COLORS[state]}));
    }

    /** Also what cannot be dragged any more has a form that works: a note, or attended after all. */
    open(record) {
        const {canEdit} = this.model.meta;
        this.addDialog(
            FormViewDialog,
            {
                resModel: this.props.resModel,
                resId: record.id,
                viewId: this.formViewId,
                title: this.model.getLabel(record, {path: []}),
                context: this.model.meta.context,
                preventEdit: !canEdit,
                readonly: !canEdit,
            },
            // Its buttons confirm and cancel without saving
            {onClose: () => this.model.load()}
        );
    }

    /** An empty spot is a new appointment. A stretch of a table can be time to close it as well, for who may. */
    fill(row, start, stop, isDrawn = false) {
        const resource = row.path.find(({name}) => name === "resource_ids")?.value;
        if (!isDrawn || !resource || !this.canClose) {
            return this.create(row, start, stop, isDrawn);
        }
        let [from, to] = [start, stop];
        if (this.model.scale !== "day") {
            from = atHour(start, 0);
            to = DateTime.fromMillis(stop).endOf("day").startOf("minute").toMillis();
        }
        this.addDialog(ConfirmationDialog, {
            title: row.label,
            body: `${DateTime.fromMillis(start).toLocaleString({weekday: "long", day: "numeric", month: "long"})}, ${this.model.formatTimes(from, to)}`,
            confirmLabel: this.model.meta.canCreate ? _t("New Appointment") : undefined,
            confirm: () => void this.create(row, start, stop, isDrawn),
            cancelLabel: _t("Close Resource"),
            cancel: () => void this.close(resource, from, to),
            dismiss: () => {},
        });
    }

    close(resource, start, stop) {
        return this.action.doAction("pan_appointments.close_action", {
            additionalContext: {
                default_resource_ids: [[6, 0, [resource]]],
                default_start: serializeDateTime(DateTime.fromMillis(start)),
                default_stop: serializeDateTime(DateTime.fromMillis(stop)),
            },
            onClose: () => this.model.load(),
        });
    }

    /** @param {Boolean} isLong whether the stop was chosen; otherwise the type says how long it is */
    create(row, start, stop, isLong = false, extra = {}) {
        const context = {...this.model.newContext(row, start, stop), ...extra};
        // Grouped by status: what is new is not cancelled
        delete context.default_state;
        const isOneDay = DateTime.fromMillis(start).hasSame(DateTime.fromMillis(stop), "day");
        if (!isLong || (this.model.scale !== "day" && isOneDay)) {
            delete context.default_stop;
        }
        this.addDialog(
            FormViewDialog,
            {
                resModel: this.props.resModel,
                viewId: this.formViewId,
                title: _t("New Appointment"),
                context,
            },
            {onClose: () => this.model.load()}
        );
    }

    /** From the button: the next half hour, or the morning of the first day on another period. */
    createNew() {
        const {period, meta} = this.model;
        const now = Date.now();
        const isNow = now >= period.start.toMillis() && now < period.stop.toMillis();
        const start = isNow ? Math.ceil(now / (HOUR / 2)) * (HOUR / 2) : atHour(period.start.toMillis(), meta.dayStart);
        this.create(null, start, start + HOUR);
    }

    /** Another one for the same customer, by the form as well: nobody is mailed by a drag alone. */
    async copy(record, {start, stop, from, to}) {
        const {resModel, context} = this.model.meta;
        const names = ["partner_id", "type_id", "user_id", "resource_ids", "places"];
        const [now] = await this.model.orm.read(resModel, [record.id], names, {context});
        const {resource_ids: commands} = this.model.changes(record, {start, stop, from, to});
        const resources = commands ? this.model.swappedIds(record, "resource_ids", commands) : now.resource_ids;
        this.create(to, start, stop, true, {
            default_partner_id: now.partner_id[0],
            default_type_id: now.type_id[0],
            default_user_id: this.model.rowValues(to).user_id || now.user_id[0],
            default_resource_ids: [[6, 0, resources]],
            default_places: now.places,
        });
    }
}

registry.category("views").add("pan_appointment_timeline", {
    ...panGanttView,
    Controller: AppointmentTimelineController,
    Model: AppointmentTimelineModel,
    Renderer: AppointmentTimelineRenderer,
});
