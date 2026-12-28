// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import {BuilderAction} from "@html_builder/core/builder_action";
import {BaseOptionComponent} from "@html_builder/core/utils";
import {SNIPPET_SPECIFIC} from "@html_builder/utils/option_sequence";
import {Plugin} from "@html_editor/plugin";
import {withSequence} from "@html_editor/utils/resource";
import {onWillStart} from "@odoo/owl";
import {_t} from "@web/core/l10n/translation";
import {registry} from "@web/core/registry";
import {useService} from "@web/core/utils/hooks";

// Only ids are kept in the page: everybody can read what is in it, also after a type is taken off
const names = new Map();

export class PanAppointmentsOption extends BaseOptionComponent {
    static template = "pan_appointments_website.PanAppointmentsOption";
    static selector = ".s_pan_appointments";

    setup() {
        super.setup();
        const orm = useService("orm");
        const website = useService("website");
        this.domain = [
            ["is_published", "=", true],
            ["website_id", "in", [false, website.currentWebsite.id]],
        ];
        onWillStart(async () => {
            const types = await orm.searchRead("pan.appointment.type", this.domain, ["display_name"]);
            names.clear();
            types.forEach((type) => names.set(type.id, type.display_name));
        });
    }
}

export class PanAppointmentTypesAction extends BuilderAction {
    static id = "panAppointmentTypes";

    getValue({editingElement}) {
        const ids = JSON.parse(editingElement.dataset.typeIds || "[]");
        return JSON.stringify(
            ids.map((id) => {
                const name = names.get(id) || _t("Not published");
                return {id, name, display_name: name};
            })
        );
    }

    apply({editingElement, value}) {
        const types = JSON.parse(value || "[]");
        types.forEach((type) => names.has(type.id) || names.set(type.id, type.display_name || type.name));
        if (types.length) {
            editingElement.dataset.typeIds = JSON.stringify(types.map((type) => type.id));
        } else {
            delete editingElement.dataset.typeIds;
        }
    }
}

class PanAppointmentsOptionPlugin extends Plugin {
    static id = "panAppointmentsOption";
    resources = {
        builder_options: [withSequence(SNIPPET_SPECIFIC, PanAppointmentsOption)],
        builder_actions: {PanAppointmentTypesAction},
    };
}

registry.category("website-plugins").add(PanAppointmentsOptionPlugin.id, PanAppointmentsOptionPlugin);
