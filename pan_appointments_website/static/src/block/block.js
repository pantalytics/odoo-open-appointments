// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import {Interaction} from "@web/public/interaction";
import {registry} from "@web/core/registry";
import {rpc} from "@web/core/network/rpc";

/** The types are asked for each time, so that one that is no longer published is gone here as well. */
export class PanAppointmentsBlock extends Interaction {
    static selector = ".s_pan_appointments";
    dynamicContent = {_root: {"t-att-class": () => ({"d-none": this.isHidden()})}};

    setup() {
        this.html = "";
    }

    get area() {
        return this.el.querySelector(".s_pan_appointments_types");
    }

    async willStart() {
        const {typeIds, layout} = this.el.dataset;
        const lang = document.documentElement.lang.replace("-", "_");
        this.html = await this.waitFor(
            rpc("/appointments/block", {type_ids: JSON.parse(typeIds || "[]"), layout, lang}, {silent: true})
        ).catch(() => "");
    }

    start() {
        // Made by the server from a template
        this.area?.replaceChildren(new Range().createContextualFragment(this.html));
    }

    destroy() {
        this.area?.replaceChildren();
    }

    /** A heading above nothing says nothing. */
    isHidden() {
        return !this.html;
    }
}

registry.category("public.interactions").add("pan_appointments_website.block", PanAppointmentsBlock);
