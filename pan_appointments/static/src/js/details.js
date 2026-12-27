// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import {Interaction} from "@web/public/interaction";
import {registry} from "@web/core/registry";
import {browser} from "@web/core/browser/browser";

/** What is missing is said at once, and the button works once. The server checks everything again. */
export class PanDetails extends Interaction {
    static selector = ".o_pan_form";
    // Before the captcha of Odoo, which sends the form by itself
    dynamicContent = {_root: {"t-on-submit.capture": this.onSubmit, "t-on-change": this.onChange}};

    /** What was typed is still there after choosing another time. In this tab only. */
    get fields() {
        return [...this.el.querySelectorAll("#name, #email, #phone, #guests")];
    }

    start() {
        const typed = JSON.parse(browser.sessionStorage.getItem("pan_details") || "{}");
        for (const field of this.fields) {
            field.value ||= typed[field.name] || "";
        }
        this.el.querySelector(".is-invalid")?.focus();
    }

    onChange() {
        const typed = Object.fromEntries(this.fields.map((field) => [field.name, field.value]));
        browser.sessionStorage.setItem("pan_details", JSON.stringify(typed));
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
        browser.sessionStorage.removeItem("pan_details");
        // In a frame there is no session that knows what is theirs when they go back
        browser.sessionStorage.setItem(
            "pan_booked",
            JSON.stringify({start: this.el.dataset.start, url: window.location.href})
        );
    }
}

registry.category("public.interactions").add("pan_appointments.details", PanDetails);
registry.category("public.interactions").add("pan_appointments.booked", PanBooked);
