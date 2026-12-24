frappe.query_reports["ERB Multi Company Profit and Loss Statement"] = {
  filters: [
    {fieldname: "companies", label: __("Viewing companies"), fieldtype: "MultiSelectList",
     default: frappe.boot.easyrent_company_scope?.selected || [],
     get_data: async (text) => {
       const response = await frappe.call("easyrent_multicompany.api.state");
       return response.message.allowed.filter((name) => !text || name.toLowerCase().includes(text.toLowerCase())).map((name) => ({value:name,description:name}));
     }},
    {fieldname:"from_date",label:__("From date"),fieldtype:"Date",default:"2026-07-01",reqd:1},
    {fieldname:"to_date",label:__("To date"),fieldtype:"Date",default:"2026-07-31",reqd:1}
  ]
};
