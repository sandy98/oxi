/**
 * <oxi-password> — Zero-dependency, form-associated Custom Web Component
 * providing a password input with an accessible reveal/hide eye toggle.
 *
 * Usage:
 *   <script src="/js/oxi-password.js" defer></script>
 *   <oxi-password name="password" placeholder="Enter password" required></oxi-password>
 *
 * Supported attributes:
 *   name, value, placeholder, required, disabled, readonly,
 *   autocomplete, minlength, maxlength, pattern, autofocus
 *
 * CSS custom properties:
 *   --oxi-pw-bg, --oxi-pw-color, --oxi-pw-border, --oxi-pw-focus,
 *   --oxi-pw-radius, --oxi-pw-height, --oxi-pw-icon-color
 */
(function () {
    "use strict";

    if (typeof window === "undefined" || !window.customElements) {
        return;
    }
    if (window.customElements.get("oxi-password")) {
        return;
    }

    const EYE_OPEN =
        '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
        '<path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/>' +
        '<circle cx="12" cy="12" r="3"/></svg>';

    const EYE_OFF =
        '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
        '<path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94"/>' +
        '<path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19"/>' +
        '<line x1="1" y1="1" x2="23" y2="23"/></svg>';

    const TEMPLATE = document.createElement("template");
    TEMPLATE.innerHTML = `
        <style>
            :host {
                display: block;
                width: 100%;
                box-sizing: border-box;
                font-family: inherit;
            }
            .wrap {
                position: relative;
                display: flex;
                align-items: center;
                width: 100%;
            }
            input {
                width: 100%;
                box-sizing: border-box;
                min-height: var(--oxi-pw-height, 42px);
                padding: 0.5rem 2.65rem 0.5rem 0.75rem;
                border: 1px solid var(--oxi-pw-border, #cbd5e1);
                border-radius: var(--oxi-pw-radius, 7px);
                background: var(--oxi-pw-bg, #ffffff);
                color: var(--oxi-pw-color, #1f2937);
                font-size: 0.95rem;
                font-family: inherit;
                line-height: 1.4;
                transition: border-color 0.15s ease, box-shadow 0.15s ease;
            }
            input:focus {
                outline: none;
                border-color: var(--oxi-pw-focus, #007acc);
                box-shadow: 0 0 0 3px rgba(0, 122, 204, 0.2);
            }
            input:disabled {
                opacity: 0.65;
                cursor: not-allowed;
                background: #f1f5f9;
            }
            button {
                position: absolute;
                right: 0.35rem;
                display: inline-flex;
                align-items: center;
                justify-content: center;
                width: 34px;
                height: 34px;
                padding: 0;
                border: none;
                border-radius: 6px;
                background: transparent;
                color: var(--oxi-pw-icon-color, #64748b);
                cursor: pointer;
                transition: color 0.12s ease, background 0.12s ease;
            }
            button:hover:not(:disabled) {
                color: var(--oxi-pw-focus, #007acc);
                background: rgba(0, 122, 204, 0.08);
            }
            button:focus-visible {
                outline: 2px solid var(--oxi-pw-focus, #007acc);
                outline-offset: 1px;
            }
            button:disabled {
                opacity: 0.45;
                cursor: not-allowed;
            }
        </style>
        <div class="wrap">
            <input type="password" part="input" />
            <button type="button" part="toggle" aria-label="Show password" aria-pressed="false"></button>
        </div>
    `;

    class OxiPassword extends HTMLElement {
        static formAssociated = true;

        static get observedAttributes() {
            return [
                "name",
                "value",
                "placeholder",
                "required",
                "disabled",
                "readonly",
                "autocomplete",
                "minlength",
                "maxlength",
                "pattern",
                "autofocus",
            ];
        }

        constructor() {
            super();
            this._internals = typeof this.attachInternals === "function" ? this.attachInternals() : null;
            this._visible = false;

            const root = this.attachShadow({ mode: "open", delegatesFocus: true });
            root.appendChild(TEMPLATE.content.cloneNode(true));

            this._input = root.querySelector("input");
            this._btn = root.querySelector("button");
            this._btn.innerHTML = EYE_OPEN;

            this._input.addEventListener("input", () => {
                this._syncFormValue();
                this.dispatchEvent(new Event("input", { bubbles: true, composed: true }));
            });

            this._input.addEventListener("change", () => {
                this._syncFormValue();
                this.dispatchEvent(new Event("change", { bubbles: true, composed: true }));
            });

            this._input.addEventListener("keydown", (e) => {
                if (e.key === "Enter" && this._internals && this._internals.form) {
                    if (typeof this._internals.form.requestSubmit === "function") {
                        this._internals.form.requestSubmit();
                    }
                }
            });

            this._btn.addEventListener("click", () => {
                this.visible = !this._visible;
                this._input.focus();
            });
        }

        connectedCallback() {
            for (const attr of OxiPassword.observedAttributes) {
                if (this.hasAttribute(attr)) {
                    this._applyAttr(attr, this.getAttribute(attr));
                }
            }
            this._syncFormValue();
        }

        attributeChangedCallback(name, _oldVal, newVal) {
            this._applyAttr(name, newVal);
            this._syncFormValue();
        }

        formResetCallback() {
            const def = this.getAttribute("value") || "";
            this._input.value = def;
            this.visible = false;
            this._syncFormValue();
        }

        formDisabledCallback(disabled) {
            this._input.disabled = disabled;
            this._btn.disabled = disabled;
        }

        _applyAttr(name, val) {
            if (name === "value") {
                if (this._input.value !== (val ?? "")) {
                    this._input.value = val ?? "";
                }
            } else if (name === "required" || name === "disabled" || name === "readonly" || name === "autofocus") {
                const on = val !== null;
                this._input[name === "readonly" ? "readOnly" : name] = on;
                if (name === "disabled") {
                    this._btn.disabled = on;
                }
            } else if (name !== "name") {
                if (val === null) {
                    this._input.removeAttribute(name);
                } else {
                    this._input.setAttribute(name, val);
                }
            }
        }

        _syncFormValue() {
            if (!this._internals) return;
            this._internals.setFormValue(this._input.value);
            if (!this._input.checkValidity()) {
                this._internals.setValidity(
                    this._input.validity,
                    this._input.validationMessage,
                    this._input
                );
            } else {
                this._internals.setValidity({});
            }
        }

        get value() {
            return this._input.value;
        }

        set value(v) {
            this._input.value = v == null ? "" : String(v);
            this._syncFormValue();
        }

        get name() {
            return this.getAttribute("name") || "";
        }

        set name(v) {
            if (v == null) this.removeAttribute("name");
            else this.setAttribute("name", String(v));
        }

        get visible() {
            return this._visible;
        }

        set visible(v) {
            this._visible = Boolean(v);
            this._input.type = this._visible ? "text" : "password";
            this._btn.innerHTML = this._visible ? EYE_OFF : EYE_OPEN;
            this._btn.setAttribute("aria-label", this._visible ? "Hide password" : "Show password");
            this._btn.setAttribute("aria-pressed", String(this._visible));
        }

        get form() {
            return this._internals ? this._internals.form : null;
        }

        checkValidity() {
            this._syncFormValue();
            return this._internals ? this._internals.checkValidity() : this._input.checkValidity();
        }

        reportValidity() {
            this._syncFormValue();
            return this._internals ? this._internals.reportValidity() : this._input.reportValidity();
        }

        focus(options) {
            this._input.focus(options);
        }
    }

    window.customElements.define("oxi-password", OxiPassword);
})();
