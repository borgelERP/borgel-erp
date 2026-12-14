frappe.query_reports["Borgel Price Comparison"] = {
	filters: [
		{
			fieldname: "request_for_quotation",
			label: __("Request for Quotation"),
			fieldtype: "Link",
			options: "Request for Quotation",
			reqd: 1,
		},
	],

	formatter(value, row, column, data, default_formatter) {
		if (data && data.is_total_row && (value == null || ["qty", "uom"].includes(column.fieldname))) {
			return "";
		}
		let out = default_formatter(value, row, column, data);
		if (!data) return out;
		const match = /^(rate|amount)_(\d+)$/.exec(column.fieldname);
		if (match && data[`is_best_${match[2]}`] && value != null) {
			out = `<span class="borgel-best-price">${out}</span>`;
		}
		if (data.is_total_row) out = `<b>${out}</b>`;
		return out;
	},

	onload(report) {
		report.page.add_inner_button(__("Award"), () => borgel_award_dialog(report));
	},
};

function borgel_award_dialog(report) {
	const rfq = report.get_filter_value("request_for_quotation");
	if (!rfq) {
		frappe.msgprint(__("Select a request for quotation."));
		return;
	}
	frappe.call({
		method: "borgel_erp.borgel_einkauf.purchasing.get_price_comparison",
		args: { request_for_quotation: rfq },
		callback({ message: data }) {
			const options = data.suppliers
				.filter((s) => data.submitted[s])
				.map((s) => ({ label: s, value: data.supplier_quotations[s] }));
			if (!options.length) {
				frappe.msgprint(__("No submitted supplier quotation yet."));
				return;
			}
			const best = data.best_total_supplier;
			const dialog = new frappe.ui.Dialog({
				title: __("Award"),
				fields: [
					{
						fieldname: "supplier_quotation",
						label: __("Supplier"),
						fieldtype: "Select",
						options: options,
						default:
							best && data.submitted[best]
								? data.supplier_quotations[best]
								: options[0].value,
						reqd: 1,
						description: best ? __("Lowest complete quotation: {0}", [best]) : "",
					},
				],
				primary_action_label: __("Create Purchase Order"),
				primary_action({ supplier_quotation }) {
					frappe.call({
						method: "borgel_erp.borgel_einkauf.purchasing.award_supplier_quotation",
						args: { supplier_quotation },
						freeze: true,
						callback({ message: po }) {
							dialog.hide();
							frappe.set_route("Form", "Purchase Order", po);
						},
					});
				},
			});
			dialog.show();
		},
	});
}
