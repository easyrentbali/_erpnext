/* Preserve native Frappe controls, permission checks and report rendering. */
(() => {
  const method = "easyrent_multicompany.api.";
  let current = null;
  let requestNumber = 0;
  const reportNames = ["General Ledger", "Trial Balance", "Balance Sheet", "Profit and Loss Statement", "Cash Flow", "Accounts Receivable", "Accounts Payable"];

  async function load() {
    const request = ++requestNumber;
    const result = await frappe.call(method + "state");
    if (request !== requestNumber) return;
    current = result.message;
    // Native boot data can be cached per user. Restore the session's posting
    // default locally without changing another session's saved user defaults.
    frappe.defaults.set_user_default_local("Company", current.posting);
    frappe.defaults.set_user_default_local("company", current.posting);
    const button = document.getElementById("erb-company-scope");
    if (button) {
      const label = button.querySelector(".erb-company-label");
      (label || button).textContent = current.selected.length === 1 ? __("Company") : __("Companies ({0})", [current.selected.length]);
      button.title = __("Viewing: {0}. Posting: {1}", [current.selected.join(", "), current.posting || __("None")]);
    }
  }

  async function choose() {
    await load();
    if (!current?.allowed.length) {
      frappe.msgprint(__("No permitted companies are available. Ask your administrator to review access."));
      return;
    }
    const dialog = new frappe.ui.Dialog({
      title: __("Companies"),
      fields: [
        { fieldname: "viewing", label: __("Viewing companies"), fieldtype: "MultiCheck", columns: 1,
          options: current.allowed.map((name) => ({ label: name, value: name, checked: current.selected.includes(name) })) },
        { fieldname: "posting", label: __("Posting company"), fieldtype: "Link", options: "Company", reqd: 1,
          default: current.posting, get_query: () => ({ filters: [["Company", "name", "in", current.allowed]] }),
          description: __("New transactions use one company. Viewing companies control the accounting lists and multi-company reports.") },
      ],
      primary_action_label: __("Apply"),
      async primary_action(values) {
        dialog.disable_primary_action();
        try {
          const result = await frappe.call({ method: method + "select", type: "POST",
            args: { companies: values.viewing, posting_company: values.posting } });
          current = result.message;
          dialog.hide();
          // Reload boot defaults and discard stale list/report/chart responses.
          window.location.reload();
        } catch (error) {
          dialog.enable_primary_action();
          frappe.show_alert({ message: __("Company selection could not be saved. Review access and try again."), indicator: "red" });
        }
      },
      secondary_action_label: __("Reports"),
      secondary_action() {
        dialog.hide();
        frappe.set_route("List", "Report", { name: ["like", "ERB Multi Company%"] });
      },
    });
    dialog.show();
  }

  function mount() {
    if (!window.frappe?.session || frappe.session.user === "Guest") return;
    const toolbar = document.querySelector(".dock-utilities, .navbar .navbar-right, .navbar .navbar-nav, header .navbar-nav");
    if (!toolbar || document.getElementById("erb-company-scope")) return;
    const item = document.createElement(toolbar.classList.contains("dock-utilities") ? "div" : "li");
    item.className = "nav-item";
    const button = document.createElement("button");
    button.id = "erb-company-scope";
    button.type = "button";
    button.className = toolbar.classList.contains("dock-utilities") ? "dock-item" : "btn btn-default btn-sm";
    const label = document.createElement("span");
    const inDock = toolbar.classList.contains("dock-utilities");
    label.className = "erb-company-label" + (inDock ? " sr-only" : "");
    label.textContent = __("Companies");
    if (inDock) button.innerHTML = frappe.utils.icon("landmark", "sm");
    button.append(label);
    button.setAttribute("aria-label", __("Choose viewing and posting companies"));
    button.addEventListener("click", () => choose().catch(() => frappe.msgprint(__("Company settings could not be loaded. Try again."))));
    item.append(button);
    toolbar.prepend(item);
    load().catch(() => { button.title = __("Company settings could not be loaded. Click to retry."); });
  }
  $(document).on("app_ready", mount);
  frappe.after_ajax(mount);
  // Desk16 mounts and replaces its dock after the script boot event. Observe
  // DOM availability rather than polling or relying on the removed navbar.
  new MutationObserver(() => {
    if (!document.getElementById("erb-company-scope")) mount();
  }).observe(document.body, { childList: true, subtree: true });
  window.easyrentCompanyScope = { load, choose, reportNames };
})();
