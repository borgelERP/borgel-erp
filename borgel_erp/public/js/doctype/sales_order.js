// Customer order: hand selected positions over to purchasing as requests for quotation.
frappe.ui.form.on("Sales Order", {
	refresh(frm) {
		if (frm.doc.docstatus !== 1 || !frappe.model.can_create("Request for Quotation")) return;
		frm.add_custom_button(
			__("Requests for Quotation"),
			() => borgel_rfq_dialog(frm),
			__("Create")
		);
	},
});

function borgel_rfq_dialog(frm) {
	frappe.call({
		method: "borgel_erp.borgel_einkauf.purchasing.get_items_for_rfq",
		args: { sales_order: frm.doc.name },
		callback({ message: items }) {
			const dialog = new frappe.ui.Dialog({
				title: __("Create Requests for Quotation"),
				size: "extra-large",
				fields: [
					{
						fieldname: "group_by_cost_group",
						fieldtype: "Check",
						label: __("One request per cost group"),
						default: 1,
						description: __(
							"Each supplier only receives the positions of its trade. Suppliers are taken from the cost group."
						),
					},
					{
						fieldname: "suppliers",
						fieldtype: "MultiSelectList",
						label: __("Suppliers (optional, overrides cost group)"),
						get_data: (txt) => frappe.db.get_link_options("Supplier", txt),
					},
					{
						fieldname: "items",
						fieldtype: "Table",
						label: __("Positions"),
						cannot_add_rows: true,
						in_place_edit: true,
						data: items.map((row) => ({ ...row, select: row.already_requested ? 0 : 1 })),
						fields: [
							{ fieldname: "select", fieldtype: "Check", label: __("Request"), in_list_view: 1, columns: 1 },
							{ fieldname: "oz", fieldtype: "Data", label: __("Position No. (OZ)"), in_list_view: 1, read_only: 1, columns: 1 },
							{ fieldname: "item_name", fieldtype: "Data", label: __("Short Text"), in_list_view: 1, read_only: 1, columns: 3 },
							{ fieldname: "qty", fieldtype: "Float", label: __("Quantity"), in_list_view: 1, read_only: 1, columns: 1 },
							{ fieldname: "uom", fieldtype: "Data", label: __("Unit"), in_list_view: 1, read_only: 1, columns: 1 },
							{ fieldname: "cost_group", fieldtype: "Link", options: "Borgel Cost Group", label: __("Cost Group"), in_list_view: 1, read_only: 1, columns: 2 },
							{ fieldname: "already_requested", fieldtype: "Check", label: __("Already requested"), in_list_view: 1, read_only: 1, columns: 1 },
							{ fieldname: "name", fieldtype: "Data", hidden: 1 },
						],
					},
				],
				primary_action_label: __("Create"),
				primary_action(values) {
					const selected = (values.items || []).filter((r) => r.select).map((r) => r.name);
					if (!selected.length) {
						frappe.msgprint(__("Select at least one item."));
						return;
					}
					frappe.call({
						method: "borgel_erp.borgel_einkauf.purchasing.make_rfqs_from_sales_order",
						args: {
							sales_order: frm.doc.name,
							items: selected,
							group_by_cost_group: values.group_by_cost_group,
							suppliers: values.suppliers || [],
						},
						freeze: true,
						freeze_message: __("Creating requests for quotation"),
						callback({ message: names }) {
							dialog.hide();
							if (names.length === 1) {
								frappe.set_route("Form", "Request for Quotation", names[0]);
							} else {
								frappe.set_route("List", "Request for Quotation", { borgel_sales_order: frm.doc.name });
							}
							frappe.show_alert({ message: __("{0} requests for quotation created", [names.length]), indicator: "green" });
						},
					});
				},
			});
			dialog.show();
		},
	});
}
