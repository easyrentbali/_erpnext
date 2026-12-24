frappe.pages["erb-company-accounting"].on_page_load = function (wrapper) {
  const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Company Accounting"), single_column: true });
  const start = page.add_field({ fieldname: "from_date", label: __("From date"), fieldtype: "Date", default: "2026-07-01" });
  const end = page.add_field({ fieldname: "to_date", label: __("To date"), fieldtype: "Date", default: "2026-07-31" });
  const body = document.createElement("div");
  body.className = "frappe-list";
  page.main.append(body);
  let sequence = 0;
  async function refresh() {
    const request = ++sequence;
    body.textContent = __("Loading accounting movements…");
    try {
      const response = await frappe.call({ method: "easyrent_multicompany.api.dashboard", args: { from_date: start.get_value(), to_date: end.get_value() } });
      if (request !== sequence) return;
      const data = response.message;
      body.replaceChildren();
      const heading = document.createElement("p");
      heading.className = "text-muted";
      heading.textContent = __("Viewing {0}", [data.scope.selected.join(", ")]);
      body.append(heading);
      if (!data.rows.length) {
        body.append(document.createTextNode(__("No permitted companies are selected.")));
        return;
      }
      const table = document.createElement("table");
      table.className = "table table-bordered";
      const fields = [["company", "Company"], ["currency", "Currency"], ["sales_invoices", "Sales invoices"],
        ["purchase_bills", "Purchase bills"], ["payment_entries", "Native payments"], ["income", "Income"],
        ["expense", "Expense"], ["profit", "Profit"], ["bank_debit", "Bank/cash debit"], ["bank_credit", "Bank/cash credit"]];
      const head = table.createTHead().insertRow();
      for (const [, label] of fields) {
        const th = document.createElement("th");
        th.scope = "col";
        th.textContent = __(label);
        head.append(th);
      }
      const rows = table.createTBody();
      for (const record of data.rows) {
        const row = rows.insertRow();
        for (const [field] of fields) {
          const cell = row.insertCell();
          cell.textContent = String(record[field] ?? "");
          if (!["company", "currency"].includes(field)) cell.className = "text-right";
        }
      }
      const scroll = document.createElement("div");
      scroll.className = "table-responsive";
      scroll.append(table);
      body.append(scroll);
      const notice = document.createElement("p");
      notice.className = "text-muted";
      notice.textContent = __(data.notice);
      body.append(notice);
    } catch (error) {
      if (request === sequence) body.textContent = __("Accounting movements could not be loaded. Review company access or narrow the date range, then refresh.");
    }
  }
  page.set_primary_action(__("Refresh"), refresh);
  page.add_inner_button(__("Companies"), () => window.easyrentCompanyScope.choose());
  for (const name of window.easyrentCompanyScope.reportNames) {
    page.add_menu_item(__(name), () => frappe.set_route("query-report", "ERB Multi Company " + name));
  }
  refresh();
};
