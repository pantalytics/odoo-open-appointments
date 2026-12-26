// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import {Interaction} from "@web/public/interaction";
import {registry} from "@web/core/registry";

/** What is missing is said at once, and the button works once. The server checks everything again. */
export class PanDetails extends Interaction {
    static selector = ".o_pan_form";
    dynamicContent = {_root: {"t-on-submit": this.onSubmit, "t-on-change": this.onChange}};

    /** What was typed is still there after choosing another time. In this tab only. */
    get fields() {
        return [...this.el.querySelectorAll("#name, #email, #phone, #guests")];
    }

    start() {
        const typed = JSON.parse(sessionStorage.getItem("pan_details") || "{}");
        for (const field of this.fields) {
            field.value ||= typed[field.name] || "";
        }
        this.el.querySelector(".is-invalid")?.focus();
    }

    onChange() {
        const typed = Object.fromEntries(this.fields.map((field) => [field.name, field.value]));
        sessionStorage.setItem("pan_details", JSON.stringify(typed));
    }

    onSubmit(ev) {
        if (!this.el.checkValidity()) {
            ev.preventDefault();
            ev.stopImmediatePropagation();
            this.el.reportValidity();
            return;
        }
        const button = this.el.querySelector("button[type=submit]");
        this.waitForTimeout(() => (button.disabled = true), 0);
        this.waitForTimeout(() => (button.disabled = false), 10000);
    }
}

/** Booked: who comes after them at the same screen does not see who they are. */
export class PanBooked extends Interaction {
    static selector = ".o_pan_booked";

    start() {
        sessionStorage.removeItem("pan_details");
    }
}

registry.category("public.interactions").add("pan_appointments.details", PanDetails);
registry.category("public.interactions").add("pan_appointments.booked", PanBooked);
