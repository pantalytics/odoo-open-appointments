// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import {Interaction} from "@web/public/interaction";
import {registry} from "@web/core/registry";

/** In a frame on another website: that page hears how high this one is, and nothing else. */
export class PanFrame extends Interaction {
    static selector = ".o_pan_appointments";

    start() {
        if (window.parent === window || !document.body.classList.contains("o_pan_framed")) {
            return;
        }
        if (this.el.classList.contains("o_pan_elsewhere")) {
            // Something is done in a window of its own: back here, show how it went
            this.addListener(document, "visibilitychange", () => {
                if (!document.hidden) {
                    window.location.reload();
                }
            });
        }
        const observer = new ResizeObserver(() => this.tell());
        observer.observe(this.el);
        this.registerCleanup(() => observer.disconnect());
    }

    tell() {
        const height = Math.ceil(this.el.getBoundingClientRect().height);
        if (height && height !== this.height) {
            this.height = height;
            // To any address: the server lets only the websites of the link show this page
            window.parent.postMessage({pan_appointments_height: height}, "*");
        }
    }
}

registry.category("public.interactions").add("pan_appointments.frame", PanFrame);
