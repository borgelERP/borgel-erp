// Copyright (c) 2026, Borgel and contributors
// Calculation: positions with cost lines per cost group and measurement lines.

frappe.ui.form.on("Borgel Calculation", {
	setup(frm) {
		frm.set_query("main_order", () => ({
			filters: { docstatus: 1, customer: frm.doc.customer, borgel_is_addendum: 0 },
		}));
		hide_group_prices();
	},

	refresh(frm) {
		if (!frm.is_new() && frm.doc.customer) {
			frm.add_custom_button(
				__("Quotation"),
				() =>
					frappe.call({
						method: "borgel_erp.borgel_kalkulation.doctype.borgel_calculation.borgel_calculation.make_quotation",
						args: { source_name: frm.doc.name },
						freeze: true,
						freeze_message: __("Creating quotation"),
						callback: (r) => r.message && frappe.set_route("Form", "Quotation", r.message),
					}),
				__("Create")
			);
		}
		frm.set_intro(
			frm.is_new()
				? __("Add groups and positions. Open a position to enter cost lines and measurement.")
				: ""
		);
	},

	main_order(frm) {
		if (frm.doc.main_order && !frm.doc.project) {
			frappe.db.get_value("Sales Order", frm.doc.main_order, "project").then((r) => {
				if (r.message && r.message.project) frm.set_value("project", r.message.project);
			});
		}
	},
});

frappe.ui.form.on("Borgel Calculation Position", {
	positions_add(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		row.pos_id = frappe.utils.get_random(10);
		const previous = frm.doc.positions.filter((r) => r.idx < row.idx && r.oz);
		const last = previous.length ? previous[previous.length - 1] : null;
		if (last) row.oz = borgel_calc.next_oz(last);
		frm.refresh_field("positions");
	},

	edit_costs(frm, cdt, cdn) {
		borgel_calc.ensure_key(locals[cdt][cdn]);
		borgel_calc.cost_dialog(frm, locals[cdt][cdn]);
	},

	edit_measurement(frm, cdt, cdn) {
		borgel_calc.ensure_key(locals[cdt][cdn]);
		borgel_calc.measurement_dialog(frm, locals[cdt][cdn]);
	},
});

const borgel_calc = {
	ensure_key(row) {
		if (!row.pos_id) row.pos_id = frappe.utils.get_random(10);
	},

	next_oz(last) {
		// "5" (group) -> "5.1"; "5.3" -> "5.4"
		if (last.row_type === "Group") return `${last.oz}.1`;
		const parts = String(last.oz).split(".");
		const tail = parseInt(parts.pop(), 10);
		return Number.isNaN(tail) ? "" : [...parts, tail + 1].join(".");
	},

	title(group) {
		const en = (frappe.boot.lang || "de").startsWith("en");
		// number first: it is the Moss/DATEV account the actual costs are booked to
		return `${group.name} ${(en && group.title_en) || group.title_de}`;
	},

	cost_dialog(frm, position) {
		const grid = (frm.doc.__onload && frm.doc.__onload.cost_groups) || [];
		const existing = (frm.doc.costs || []).filter((c) => c.pos_id === position.pos_id);
		const override = {};
		(frm.doc.surcharges || []).forEach((s) => (override[s.cost_group] = s.surcharge_percent));
		const data = grid.map((g) => {
			const line = existing.find((c) => c.cost_group === g.name) || {};
			return {
				cost_group: g.name,
				title: borgel_calc.title(g),
				cost_type: __(g.cost_type),
				surcharge: g.name in override ? override[g.name] : g.surcharge_percent,
				description: line.description || "",
				qty: line.qty === undefined ? 1 : line.qty,
				uom: line.uom || position.uom,
				rate: line.rate || 0,
			};
		});
		// cost lines of groups that are no longer active stay visible
		existing
			.filter((c) => !grid.find((g) => g.name === c.cost_group))
			.forEach((c) => data.push({ ...c, title: c.cost_group, cost_type: __(c.cost_type) }));

		const dialog = new frappe.ui.Dialog({
			title: __("Cost Lines for {0}", [`${position.oz || ""} ${position.short_text || ""}`]),
			size: "extra-large",
			fields: [
				{
					fieldtype: "HTML",
					options: `<p class="text-muted">${
						position.price_mode === "Total"
							? __("Price mode Total: amounts cover the whole position.")
							: __("Price mode Unit: amounts are per unit of the position.")
					} ${__("Lines with a purchase rate of 0 are not saved.")} ${__(
						"Surcharges come from the cost group and can be overwritten for this calculation under Surcharges by Cost Group."
					)}</p>`,
				},
				{
					fieldname: "lines",
					fieldtype: "Table",
					cannot_add_rows: true,
					cannot_delete_rows: true,
					in_place_edit: true,
					data,
					fields: [
						{ fieldname: "cost_group", fieldtype: "Data", read_only: 1, hidden: 1 },
						{ fieldname: "title", label: __("Cost Group"), fieldtype: "Data", read_only: 1, in_list_view: 1, columns: 3 },
						{ fieldname: "cost_type", label: __("Cost Type"), fieldtype: "Data", read_only: 1, in_list_view: 1, columns: 1 },
						{ fieldname: "description", label: __("Description"), fieldtype: "Data", in_list_view: 1, columns: 2 },
						{ fieldname: "qty", label: __("Quantity"), fieldtype: "Float", in_list_view: 1, columns: 1 },
						{ fieldname: "uom", label: __("Unit"), fieldtype: "Link", options: "UOM", in_list_view: 1, columns: 1 },
						{ fieldname: "rate", label: __("Purchase Rate"), fieldtype: "Currency", in_list_view: 1, columns: 2 },
						{ fieldname: "surcharge", label: __("Surcharge (%)"), fieldtype: "Percent", read_only: 1, in_list_view: 1, columns: 1 },
					],
				},
			],
			primary_action_label: __("Apply"),
			primary_action(values) {
				frm.doc.costs = (frm.doc.costs || []).filter((c) => c.pos_id !== position.pos_id);
				(values.lines || [])
					.filter((l) => flt(l.rate) !== 0)
					.forEach((l) => {
						const row = frm.add_child("costs");
						Object.assign(row, {
							pos_id: position.pos_id,
							position_oz: position.oz,
							cost_group: l.cost_group,
							description: l.description,
							qty: l.qty,
							uom: l.uom,
							rate: l.rate,
						});
					});
				frm.doc.costs.forEach((c, i) => (c.idx = i + 1));
				dialog.hide();
				frm.dirty();
				frm.save();
			},
		});
		dialog.show();
	},

	measurement_dialog(frm, position) {
		const existing = (frm.doc.measurements || []).filter((m) => m.pos_id === position.pos_id);
		const dialog = new frappe.ui.Dialog({
			title: __("Measurement for {0}", [`${position.oz || ""} ${position.short_text || ""}`]),
			size: "large",
			fields: [
				{
					fieldtype: "HTML",
					options: `<p class="text-muted">${__(
						"Each line is a formula, e.g. 2*(12,5+3). The results add up to the quantity of the position."
					)}</p>`,
				},
				{
					fieldname: "lines",
					fieldtype: "Table",
					in_place_edit: true,
					data: existing.map((m) => ({ description: m.description, formula: m.formula })),
					fields: [
						{ fieldname: "description", label: __("Description"), fieldtype: "Data", in_list_view: 1, columns: 5 },
						{ fieldname: "formula", label: __("Formula"), fieldtype: "Data", in_list_view: 1, columns: 5, reqd: 1 },
					],
				},
			],
			primary_action_label: __("Apply"),
			primary_action(values) {
				frm.doc.measurements = (frm.doc.measurements || []).filter((m) => m.pos_id !== position.pos_id);
				(values.lines || [])
					.filter((l) => l.formula)
					.forEach((l) => {
						const row = frm.add_child("measurements");
						Object.assign(row, {
							pos_id: position.pos_id,
							position_oz: position.oz,
							description: l.description,
							formula: l.formula,
						});
					});
				frm.doc.measurements.forEach((m, i) => (m.idx = i + 1));
				dialog.hide();
				frm.dirty();
				frm.save();
			},
		});
		dialog.show();
	},
};

// Group rows carry only a sum: show their unit price and unit cost empty instead of 0,00.
function hide_group_prices() {
	["unit_price", "unit_cost"].forEach((fieldname) => {
		// frappe.format looks up the formatter on the doctype's meta docfield
		const df = frappe.meta.get_docfield("Borgel Calculation Position", fieldname);
		if (!df) return;
		df.formatter = (value, field, options, doc) =>
			doc && doc.row_type === "Group"
				? ""
				: frappe.form.formatters.Currency(value, field, options, doc);
	});
}
