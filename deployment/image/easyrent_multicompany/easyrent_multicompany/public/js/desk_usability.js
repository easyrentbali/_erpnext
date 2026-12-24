/* Native suggestions and accessible navigation, without changing field values on focus. */
(() => {
  function editableLink(control) {
    return control.input && !control.input.disabled && !control.input.readOnly &&
      !control.df.read_only && Boolean(control.get_options());
  }

  function attachLink(control) {
    const input = control.input;
    if (!input || input.dataset.erbFocusReady) return;
    input.dataset.erbFocusReady = "1";
    if (control.df.label && !input.hasAttribute("aria-label") && !input.hasAttribute("aria-labelledby")) {
      input.setAttribute("aria-label", __(control.df.label));
    }
    let browsing = false;
    input.addEventListener("focus", () => {
      // Empty fields already search on focus in native ControlLink. Populated
      // fields use that same bounded, filtered search with an empty search term.
      // Do not clear the document/input or replace its native query contract.
      if (!input.value || !editableLink(control)) return;
      browsing = true;
      control.on_input({ target: { value: "" } });
    });
    input.addEventListener("input", () => { browsing = false; });
    input.addEventListener("blur", () => { browsing = false; });
    input.addEventListener("awesomplete-select", (event) => {
      // Enter on an explicitly highlighted choice should pass the native
      // matching check. Tab retains the native keep-value/move-focus behavior.
      if (!browsing || event.originalEvent?.keyCode !== 13) return;
      const item = control.awesomplete.get_item(event.text.value);
      if (!item || item.action) return;
      const label = control.get_translated(item.label || item.value);
      control.set_input_value(label);
      control.awesomplete_term = label;
      browsing = false;
    }, true);
  }

  function syncSidebar() {
    document.querySelectorAll(".section-item").forEach((section, index) => {
      const button = section.querySelector(":scope > .standard-sidebar-item .drop-icon");
      const children = section.querySelector(":scope > .nested-container");
      const label = section.querySelector(".sidebar-item-label")?.textContent.trim();
      if (!button || !children || !label) return;
      if (!children.id) children.id = "erb-sidebar-group-" + index;
      button.type = "button";
      button.setAttribute("aria-label", label);
      button.setAttribute("aria-controls", children.id);
      button.setAttribute("aria-expanded", String(!children.classList.contains("hidden")));
    });
  }

  function install() {
    const Link = window.frappe?.ui?.form?.ControlLink;
    if (!Link || Link.prototype.erbFocusReady) return;
    const makeInput = Link.prototype.make_input;
    Link.prototype.make_input = function (...args) {
      const result = makeInput.apply(this, args);
      attachLink(this);
      return result;
    };
    Link.prototype.erbFocusReady = true;
    // Pointer clicks already open a native Select. Opening it a second time
    // during that click's focus transition can close the browser's picker.
    let pointerFocus = false;
    document.addEventListener("pointerdown", () => { pointerFocus = true; }, true);
    document.addEventListener("keydown", () => { pointerFocus = false; }, true);
    document.addEventListener("focusin", (event) => {
      const target = event.target;
      if (!pointerFocus && target.matches("select[data-fieldtype='Select']") &&
          navigator.userActivation?.isActive && typeof target.showPicker === "function") {
        try { target.showPicker(); } catch (_) { /* Native keyboard/click fallback. */ }
      }
    });
    document.addEventListener("click", (event) => {
      if (event.target.closest(".section-item > .standard-sidebar-item")) queueMicrotask(syncSidebar);
    });
    let queued = false;
    new MutationObserver(() => {
      if (queued) return;
      queued = true;
      requestAnimationFrame(() => { queued = false; syncSidebar(); });
    }).observe(document.body, { childList: true, subtree: true });
    syncSidebar();
  }

  window.easyrentDeskUsability = { attachLink, editableLink, syncSidebar, install };
  $(document).on("app_ready", install);
  frappe.after_ajax(install);
})();
