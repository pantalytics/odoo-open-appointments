// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import {Interaction} from "@web/public/interaction";
import {registry} from "@web/core/registry";

/** What is missing is said at once, and the button works once. The server checks everything again. */
export class PanDetails extends Interaction {
    static selector = ".o_pan_form";
    dynamicContent = {_root: {"t-on-submit": this.onSubmit}};

    start() {
        this.el.querySelector(".is-invalid")?.focus();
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

registry.category("public.interactions").add("pan_appointments.details", PanDetails);
