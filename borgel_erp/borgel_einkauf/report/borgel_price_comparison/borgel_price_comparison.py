import frappe
from frappe import _

from borgel_erp.borgel_einkauf.purchasing import get_price_comparison


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.get("request_for_quotation"):
		return [], [], _("Select a request for quotation.")

	data = get_price_comparison(filters.request_for_quotation)
	suppliers = data["suppliers"]

	columns = [
		{"fieldname": "oz", "label": _("Position No. (OZ)"), "fieldtype": "Data", "width": 90},
		{"fieldname": "item_name", "label": _("Short Text"), "fieldtype": "Data", "width": 220},
		{"fieldname": "qty", "label": _("Quantity"), "fieldtype": "Float", "width": 90},
		{"fieldname": "uom", "label": _("Unit"), "fieldtype": "Link", "options": "UOM", "width": 70},
	]
	for idx, supplier in enumerate(suppliers):
		columns.append(
			{"fieldname": f"rate_{idx}", "label": _("{0}: Unit Price").format(supplier), "fieldtype": "Currency", "width": 170}
		)
		columns.append(
			{"fieldname": f"amount_{idx}", "label": _("{0}: Total").format(supplier), "fieldtype": "Currency", "width": 170}
		)
	columns.append(
		{"fieldname": "best_supplier", "label": _("Best Price"), "fieldtype": "Link", "options": "Supplier", "width": 150}
	)

	rows = []
	for row in data["rows"]:
		out = {k: row[k] for k in ("oz", "item_code", "item_name", "qty", "uom", "best_supplier")}
		for idx, supplier in enumerate(suppliers):
			rate = row["rates"].get(supplier)
			out[f"rate_{idx}"] = rate
			out[f"amount_{idx}"] = rate * row["qty"] if rate is not None else None
			out[f"is_best_{idx}"] = supplier == row["best_supplier"]
		rows.append(out)

	if rows:
		total = {"item_name": _("Total"), "is_total_row": 1, "qty": None, "best_supplier": data["best_total_supplier"]}
		for idx, supplier in enumerate(suppliers):
			total[f"amount_{idx}"] = data["totals"][supplier] if data["complete"][supplier] else None
			total[f"is_best_{idx}"] = supplier == data["best_total_supplier"]
		rows.append(total)

	message = None
	incomplete = [s for s in suppliers if not data["complete"][s]]
	if incomplete:
		message = _("Incomplete quotations (no total): {0}").format(", ".join(incomplete))

	return columns, rows, message
