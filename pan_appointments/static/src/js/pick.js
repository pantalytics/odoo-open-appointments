// Copyright 2026 Pantalytics B.V.
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import {Interaction} from "@web/public/interaction";
import {registry} from "@web/core/registry";
import {browser} from "@web/core/browser/browser";
import {rpc} from "@web/core/network/rpc";

/** The month, the times of a day, and with whom. The server decides what is free, also when booking. */
export class PanPickTime extends Interaction {
    static selector = ".o_pan_pick";
    dynamicContent = {
        ".o_pan_reload": {"t-on-change": this.onChoice},
        ".o_pan_previous": {"t-on-click": () => this.load(this.month.previous)},
        ".o_pan_next": {"t-on-click": () => this.load(this.month.next)},
        ".o_pan_weeks": {"t-on-click": this.onDay},
        ".o_pan_times": {"t-on-click": this.onTime},
        ".o_pan_person": {"t-on-click": (ev) => this.go(ev.currentTarget.dataset.id)},
    };

    setup() {
        this.month = {};
        this.asked = 0;
    }

    async willStart() {
        // Their own clock, unless they or the type chose another one
        const tz = this.find("tz");
        const asked = new URLSearchParams(window.location.search).get("tz");
        this.goBack();
        const own = Intl.DateTimeFormat().resolvedOptions().timeZone;
        const known = tz && [...tz.options].some((option) => option.value === own);
        // On a first visit only the browser knows it. Odoo puts it in a cookie for the next page
        if (known && !asked && !this.el.dataset.token && !this.el.querySelector(".fa-map-marker")) {
            tz.value = own;
        }
    }

    start() {
        this.day = this.el.dataset.day;
        this.load(this.day?.slice(0, 7));
    }

    /** Back in a frame after booking: the time that is taken is their own. Elsewhere the server knows. */
    goBack() {
        const query = new URLSearchParams(window.location.search);
        const booked = JSON.parse(browser.sessionStorage.getItem("pan_booked") || "{}");
        if (this.el.dataset.embed && query.get("taken") && booked.start === query.get("start")) {
            window.location.replace(booked.url);
        }
    }

    find(name) {
        return this.el.querySelector(`select[name=${name}]`);
    }

    show(selector, visible) {
        this.el.querySelector(selector)?.classList.toggle("d-none", !visible);
    }

    get who() {
        return this.find("who")?.value || this.el.dataset.chosen;
    }

    onChoice() {
        return this.load(this.month.shown);
    }

    async load(month) {
        const asked = ++this.asked;
        const {type, invite, token, assign, embed} = this.el.dataset;
        this.el.querySelector(".o_pan_month").classList.add("o_pan_loading");
        this.show(".o_pan_failed", false);
        let result = null;
        try {
            result = await this.waitFor(
                rpc(`/appointments/${type}/times`, {
                    month,
                    invite,
                    token,
                    who: assign === "time_first" ? false : this.who,
                    places: this.find("places")?.value || 1,
                    tz: this.find("tz")?.value,
                    lang: document.documentElement.lang.replace("-", "_"),
                    embed,
                })
            );
        } catch {
            this.show(".o_pan_failed", asked === this.asked);
            return;
        }
        if (asked === this.asked) {
            this.month = result;
            this.draw();
        }
    }

    draw() {
        const {title, weekdays, weeks, previous, next} = this.month;
        const days = weeks.flat();
        const free = days.filter((day) => day.times.length);
        this.month.shown = days.find((day) => day.day)?.date.slice(0, 7);
        this.el.querySelector(".o_pan_month").classList.remove("o_pan_loading");
        this.el.querySelector(".o_pan_title").textContent = title;
        this.el.querySelector(".o_pan_previous").disabled = !previous;
        this.el.querySelector(".o_pan_next").disabled = !next;
        this.el.querySelector(".o_pan_weekdays").replaceChildren(
            ...weekdays.map((name) => this.make("th", {scope: "col"}, name))
        );
        this.el.querySelector(".o_pan_weeks").replaceChildren(
            ...weeks.map((week) => {
                const row = this.make("tr");
                row.append(...week.map((day) => this.drawDay(day)));
                return row;
            })
        );
        this.show(".o_pan_none", !free.length);
        const again = free.find((day) => day.date === this.day);
        this.pickDay(again || free[0]);
    }

    drawDay(day) {
        const cell = this.make("td");
        if (day.times.length) {
            const attributes = {type: "button", class: "btn o_pan_day", "aria-label": day.label};
            cell.append(this.make("button", {...attributes, "data-date": day.date}, day.day));
        } else {
            cell.append(this.make("span", {class: "o_pan_full text-muted"}, day.day));
        }
        return cell;
    }

    make(tag, attributes = {}, text = "") {
        const element = document.createElement(tag);
        for (const [name, value] of Object.entries(attributes)) {
            element.setAttribute(name, value);
        }
        element.textContent = text;
        return element;
    }

    onDay(ev) {
        const button = ev.target.closest(".o_pan_day");
        if (button) {
            const days = this.month.weeks.flat();
            this.pickDay(days.find((day) => day.date === button.dataset.date));
            const title = this.el.querySelector(".o_pan_day_title");
            title.focus({preventScroll: true});
            if (window.matchMedia("(max-width: 767px)").matches) {
                title.scrollIntoView({behavior: "smooth"});
            }
        }
    }

    pickDay(day) {
        this.time = null;
        this.day = day?.date;
        this.show(".o_pan_day_times", day);
        this.show(".o_pan_choose_who", false);
        this.show(".o_pan_move", false);
        if (!day) {
            return;
        }
        for (const button of this.el.querySelectorAll(".o_pan_day")) {
            const chosen = button.dataset.date === day.date;
            button.classList.toggle("btn-primary", chosen);
            button.setAttribute("aria-pressed", chosen);
        }
        this.el.querySelector(".o_pan_day_title").textContent = day.label;
        this.el.querySelector(".o_pan_times").replaceChildren(
            ...day.times.map((time) =>
                this.make(
                    "button",
                    {type: "button", class: "btn btn-outline-primary", "data-start": time.start},
                    time.label
                )
            )
        );
    }

    onTime(ev) {
        const button = ev.target.closest("[data-start]");
        if (!button) {
            return;
        }
        const day = this.month.weeks.flat().find((one) => one.date === this.day);
        this.time = day.times.find((time) => time.start === button.dataset.start);
        for (const other of this.el.querySelectorAll(".o_pan_times .btn")) {
            other.classList.toggle("active", other === button);
        }
        const people = this.el.querySelectorAll(".o_pan_person");
        if (!people.length) {
            this.go(this.who);
            return;
        }
        for (const person of people) {
            person.classList.toggle("d-none", !this.time.who.includes(Number(person.dataset.id)));
        }
        this.show(".o_pan_move", false);
        this.show(".o_pan_choose_who", true);
        this.el.querySelector(".o_pan_choose_who").scrollIntoView({behavior: "smooth", block: "nearest"});
    }

    /** On to the form, or for a move the button that does it. */
    go(who) {
        const {details, invite, token, embed} = this.el.dataset;
        const start = this.time.start;
        if (token) {
            const form = this.el.querySelector(".o_pan_move");
            form.elements.start.value = start;
            form.elements.who.value = who || "";
            const day = this.el.querySelector(".o_pan_day_title").textContent;
            this.el.querySelector(".o_pan_move_to").textContent = `${day}, ${this.time.label}`;
            this.show(".o_pan_move", true);
            form.scrollIntoView({behavior: "smooth", block: "nearest"});
            return;
        }
        const query = new URLSearchParams({
            start,
            invite: invite || "",
            who: who || "",
            places: this.find("places")?.value || 1,
            tz: this.month.tz,
        });
        if (embed) {
            query.set("embed", embed);
        }
        window.location.href = `${details}?${query}`;
    }
}

registry.category("public.interactions").add("pan_appointments.pick", PanPickTime);
