"""Surcharges move from the cost type (per calculation) to the cost group (master data, default 25 %).

Existing calculations get one surcharge row per cost group they use, carrying the surcharge their cost
type had, so no price changes.
"""

import frappe
from frappe.utils import flt

DEFAULT = 25
FIELD_BY_TYPE = {
	"Material": "surcharge_material",
	"Labour": "surcharge_labour",
	"Equipment": "surcharge_equipment",
	"Subcontracting": "surcharge_subcontracting",
	"Other": "surcharge_other",
}


def execute():
	frappe.reload_doc("borgel_einkauf", "doctype", "borgel_cost_group")
	frappe.reload_doc("borgel_kalkulation", "doctype", "borgel_calculation_surcharge")
	frappe.reload_doc("borgel_kalkulation", "doctype", "borgel_calculation_cost")
	frappe.reload_doc("borgel_kalkulation", "doctype", "borgel_calculation")

	# the field existed unused before; every group starts at the default
	for name in frappe.get_all("Borgel Cost Group", filters={"surcharge_percent": ("in", [0, None])}, pluck="name"):
		frappe.db.set_value("Borgel Cost Group", name, "surcharge_percent", DEFAULT, update_modified=False)

	for name in frappe.get_all("Borgel Calculation", pluck="name"):
		calc = frappe.get_doc("Borgel Calculation", name)
		if calc.surcharges:
			continue
		seen = set()
		for line in calc.costs:
			if line.cost_group in seen or not line.cost_group:
				continue
			seen.add(line.cost_group)
			cost_type = line.cost_type or frappe.db.get_value("Borgel Cost Group", line.cost_group, "cost_type")
			calc.append("surcharges", {
				"cost_group": line.cost_group,
				"surcharge_percent": flt(calc.get(FIELD_BY_TYPE.get(cost_type, "surcharge_other"))),
			})
		calc.flags.ignore_permissions = True
		calc.flags.ignore_validate_update_after_submit = True
		before = calc.net_total
		calc.save()
		if flt(calc.net_total, 2) != flt(before, 2):
			frappe.throw(f"{name}: net total changed from {before} to {calc.net_total}")
