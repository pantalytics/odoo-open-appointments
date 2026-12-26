// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import {AttendeeCalendarController} from "@calendar/views/attendee_calendar/attendee_calendar_controller";
import {CalendarFormController} from "@calendar/views/calendar_form/calendar_form_controller";
import {AttendeeCalendarModel} from "@calendar/views/attendee_calendar/attendee_calendar_model";
import {CalendarModel} from "@web/views/calendar/calendar_model";
import {calendarView} from "@web/views/calendar/calendar_view";
import {patch} from "@web/core/utils/patch";
import {registry} from "@web/core/registry";
import {user} from "@web/core/user";

/** Deleting the meeting of an appointment tells a customer: that is never one click. */
patch(AttendeeCalendarController.prototype, {
    async deleteRecord(record) {
        const mine =
            user.partnerId === record.attendeeId && user.partnerId === record.rawRecord.partner_id[0];
        if (!record.rawRecord.pan_is_booking || !mine) {
            return super.deleteRecord(...arguments);
        }
        const action = await this.orm.call("calendar.event", "action_unlink_event", [record.id]);
        if (action.type === "ir.actions.act_window") {
            await this.actionService.doAction(action, {onClose: () => this.model.load()});
        } else {
            await this.model.load();
        }
    },
});

patch(CalendarFormController.prototype, {
    async deleteRecord() {
        if (!this.model.root.data.pan_is_booking) {
            return super.deleteRecord(...arguments);
        }
        const id = this.model.root.resId;
        const action = await this.orm.call("calendar.event", "action_unlink_event", [id]);
        if (action.type === "ir.actions.act_window") {
            await this.actionService.doAction(action, {onClose: () => this.env.config.historyBack()});
        } else {
            this.env.config.historyBack();
        }
    },
});

/** What was dragged to a time that is taken goes back to where it is. */
async function orBack(model, update) {
    try {
        return await update();
    } catch (error) {
        model.notify();
        throw error;
    }
}

patch(AttendeeCalendarModel.prototype, {
    async updateRecord(record) {
        const update = () => super.updateRecord(...arguments);
        return this.records[record.id]?.rawRecord.pan_is_booking ? orBack(this, update) : update();
    },
});

class BookingCalendarModel extends CalendarModel {
    async updateRecord() {
        return orBack(this, () => super.updateRecord(...arguments));
    }
}

registry.category("views").add("pan_appointment_calendar", {...calendarView, Model: BookingCalendarModel});
