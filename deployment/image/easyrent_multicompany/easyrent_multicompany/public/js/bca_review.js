frappe.ui.form.on('ERB BCA Review', {
  refresh(frm) {
    frm.set_query('bank_account', () => ({ filters: { company: frm.doc.company, is_company_account: 1 } }));
    if (frm.is_new()) return;
    if (!frm.doc.native_import) {
      frm.add_custom_button(__('Parse / validasi BCA'), async () => {
        await frm.call({ method: 'easyrent_multicompany.bca_statement.parse_review', args: { name: frm.doc.name }, freeze: true,
          freeze_message: __('Memeriksa file privat, rekening, periode dan saldo...') });
        await frm.reload_doc();
      });
    }
    if (frm.doc.status === 'Ready' && !frm.doc.native_import) {
      frm.add_custom_button(__('Impor baris terpilih'), async () => {
        if (frm.is_dirty()) await frm.save();
        await frm.call({ method: 'easyrent_multicompany.bca_statement.queue_import', args: { name: frm.doc.name }, freeze: true,
          freeze_message: __('Menyimpan pilihan dan menyiapkan impor native...') });
        await frm.reload_doc();
      });
    }
    if (frm.doc.native_import) {
      frm.add_custom_button(__('Buka impor native / hasil'), () => frappe.set_route('Form', 'Bank Statement Import', frm.doc.native_import));
      frm.add_custom_button(__('Verifikasi hasil native'), async () => {
        await frm.call({ method: 'easyrent_multicompany.bca_statement.refresh_import', args: { name: frm.doc.name }, freeze: true });
        await frm.reload_doc();
      });
    }
    if (frm.doc.status === 'Imported') frm.add_custom_button(__('Pencocokan Finance'), () => frappe.set_route('bank-reconciliation-tool', { company: frm.doc.company, bank_account: frm.doc.bank_account }));
  },
});
