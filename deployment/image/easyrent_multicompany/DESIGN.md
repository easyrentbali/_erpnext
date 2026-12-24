# Native ERPNext interface contract

Mode: Operate. Preserve Frappe16's incumbent typography, neutral surfaces, toolbar density, button classes, focus styles and Dialog/MultiCheck/Link controls. Add one compact Companies toolbar button. Use the platform's own report renderer, company columns and exports. No external icon/font library, decorative animation, gradients, custom cards or monorepo ERP design-system substitution.

The approved direction is a native company-selection utility: clear viewing/posting labels, an explicit Apply action, and a Reports action leading to the accounting report list. Meaning comes from actual company names and selection counts. Long names must remain readable in the native dialog; labels and failures use plain language.

Review: HeyDamir spacing/color/copy/a11y checks and Impeccable craft-floor apply to this scoped addition. Run the required manual detector once the UI is complete, then verify its rendered result through the private hosted URL.

Form usability preserves native bounded searches and read-only states. A selected Link can browse allowed choices on focus without clearing its value. Native Select mouse clicks use the browser behavior; keyboard focus opens its picker where supported. Existing sidebar groups expose names/expanded state and the company utility fits the native icon rail.
