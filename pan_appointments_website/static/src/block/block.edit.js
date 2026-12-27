// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import {PanAppointmentsBlock} from "@pan_appointments_website/block/block";
import {registry} from "@web/core/registry";
import {_t} from "@web/core/l10n/translation";

/** In the website builder it stays, also with nothing in it. */
const PanAppointmentsBlockEdit = (Block) =>
    class extends Block {
        start() {
            super.start();
            if (!this.html && this.area) {
                const note = document.createElement("div");
                note.className = "alert alert-info mb-0";
                note.textContent = _t("No published appointment types. Visitors do not see this block.");
                this.area.replaceChildren(note);
            }
        }

        isHidden() {
            return false;
        }
    };

registry.category("public.interactions.edit").add("pan_appointments_website.block", {
    Interaction: PanAppointmentsBlock,
    mixin: PanAppointmentsBlockEdit,
});
