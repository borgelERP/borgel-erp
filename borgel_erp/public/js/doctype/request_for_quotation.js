// Request for quotation: jump to the price comparison of all supplier quotations.
frappe.ui.form.on("Request for Quotation", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Price Comparison"), () => {
			frappe.set_route("query-report", "Borgel Price Comparison", {
				request_for_quotation: frm.doc.name,
			});
		});
		if (frm.doc.borgel_sales_order) {
			frm.set_intro(
				__("Created from customer order {0}.", [frm.doc.borgel_sales_order.bold()]),
				"blue"
			);
		}
	},
});
