# Copyright (c) 2026, Borgel and contributors
# For license information, please see license.txt

"""Calculation (Kalkulation): bill of quantities with groups and positions, cost lines per position
by cost group, surcharges per cost type and measurement lines.

Rules (from the Plancraft analysis):
- Unit price = sum of cost lines + surcharge per cost type. Example: 43.60 cost with 25 % surcharge
  gives 54.50.
- Price mode "Unit": cost lines are per unit of the position. "Total": cost lines cover the whole
  position; the unit price is the total divided by the quantity.
- Measurement lines (description + formula) add up to the quantity of their position.
- A group (OZ "5") sums all positions whose OZ starts with "5.".
- The calculation number (KALK-YYYY-####) is the name of this document; the quotation created from it
  carries the same number.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from borgel_erp.borgel_kalkulation.formula import evaluate

COST_TYPES = {
	"Material": "material",
	"Labour": "labour",
	"Equipment": "equipment",
	"Subcontracting": "subcontracting",
	"Other": "other",
}


class BorgelCalculation(Document):
	def onload(self):
		self.set_onload("cost_groups", get_cost_group_grid())

	def before_insert(self):
		self.set_default_surcharges()

	def validate(self):
		self.set_language()
		self.set_addendum_no()
		self.set_position_keys()
		self.calculate_measurements()
		self.calculate_positions()
		self.calculate_groups()
		self.calculate_totals()

	# --- setup -----------------------------------------------------------------------------------
	def set_default_surcharges(self):
		settings = frappe.get_cached_doc("Borgel Calculation Settings")
		for key in COST_TYPES.values():
			field = f"surcharge_{key}"
			if self.get(field) in (None, ""):
				self.set(field, settings.get(field) or 0)

	def set_language(self):
		"""Document language follows the customer; it can be changed afterwards."""
		if self.customer and (self.is_new() or self.has_value_changed("customer")):
			self.language = frappe.db.get_value("Customer", self.customer, "language") or self.language

	def set_addendum_no(self):
		if not self.is_addendum:
			self.main_order = None
			self.addendum_no = None
			return
		if not self.main_order:
			frappe.throw(_("An addendum needs the main order it belongs to."))
		if frappe.db.get_value("Sales Order", self.main_order, "docstatus") != 1:
			frappe.throw(_("Main order {0} must be submitted.").format(self.main_order))
		if not self.addendum_no:
			others = frappe.get_all(
				"Borgel Calculation",
				filters={"main_order": self.main_order, "is_addendum": 1, "name": ("!=", self.name)},
				pluck="addendum_no",
			)
			self.addendum_no = max([0, *[o or 0 for o in others]]) + 1
		if not self.project:
			self.project = frappe.db.get_value("Sales Order", self.main_order, "project")

	def set_position_keys(self):
		seen = set()
		for row in self.positions:
			row.oz = (row.oz or "").strip()
			if not row.pos_id or row.pos_id in seen:
				row.pos_id = frappe.generate_hash(length=10)
			seen.add(row.pos_id)
		ozs = [r.oz for r in self.positions if r.oz]
		duplicates = sorted({o for o in ozs if ozs.count(o) > 1})
		if duplicates:
			frappe.throw(_("Position numbers (OZ) must be unique: {0}").format(", ".join(duplicates)))

		by_key = {r.pos_id: r for r in self.positions}
		for table in ("costs", "measurements"):
			for line in self.get(table):
				position = by_key.get(line.pos_id)
				if not position:
					frappe.throw(_("Row {0} in {1} belongs to no position.").format(line.idx, _(self.meta.get_label(table))))
				line.position_oz = position.oz

	# --- calculation -----------------------------------------------------------------------------
	def calculate_measurements(self):
		quantities = {}
		for line in self.measurements:
			line.result = evaluate(line.formula)
			quantities[line.pos_id] = quantities.get(line.pos_id, 0) + line.result
		for row in self.positions:
			row.from_measurement = 1 if row.pos_id in quantities else 0
			if row.from_measurement:
				row.qty = flt(quantities[row.pos_id], 3)

	def surcharge(self, cost_type: str) -> float:
		return flt(self.get(f"surcharge_{COST_TYPES[cost_type]}"))

	def calculate_positions(self):
		costs_by_position = {}
		for line in self.costs:
			if not line.cost_type and line.cost_group:
				line.cost_type = frappe.get_cached_value("Borgel Cost Group", line.cost_group, "cost_type")
			line.amount = flt(flt(line.qty) * flt(line.rate), 2)
			costs_by_position.setdefault(line.pos_id, []).append(line)

		self._type_costs = {key: 0.0 for key in COST_TYPES.values()}
		for row in self.positions:
			if row.row_type == "Group":
				row.qty = row.uom = None
				row.unit_cost = row.unit_price = None
				continue
			lines = costs_by_position.get(row.pos_id, [])
			qty = flt(row.qty)
			cost = 0.0
			price = 0.0
			by_group = {}
			for line in lines:
				factor = qty if row.price_mode == "Unit" else 1
				self._type_costs[COST_TYPES[line.cost_type]] += line.amount * factor
				cost += line.amount
				price += line.amount * (1 + self.surcharge(line.cost_type) / 100)
				by_group[line.cost_group] = by_group.get(line.cost_group, 0) + abs(line.amount)

			if row.price_mode == "Total":
				row.unit_cost = flt(cost / qty, 2) if qty else 0
				row.unit_price = flt(price / qty, 2) if qty else 0
				row.amount = flt(price, 2)
			else:
				row.unit_cost = flt(cost, 2)
				row.unit_price = flt(price, 2)
				row.amount = flt(row.unit_price * qty, 2)
			row.main_cost_group = max(by_group, key=by_group.get) if by_group else None

	def calculate_groups(self):
		positions = [r for r in self.positions if r.row_type != "Group"]
		for group in self.positions:
			if group.row_type != "Group":
				continue
			prefix = f"{group.oz}." if group.oz else None
			group.amount = flt(
				sum(p.amount for p in positions if prefix and p.oz.startswith(prefix)), 2
			)

	def calculate_totals(self):
		for key, value in self._type_costs.items():
			self.set(f"total_{key}", flt(value, 2))
		self.total_cost = flt(sum(self._type_costs.values()), 2)
		self.net_total = flt(sum(r.amount for r in self.positions if r.row_type != "Group"), 2)
		self.total_surcharge = flt(self.net_total - self.total_cost, 2)
		self.margin_percent = flt(self.total_surcharge / self.net_total * 100, 2) if self.net_total else 0


def get_cost_group_grid() -> list[dict]:
	"""The active cost groups in their order, offered as cost lines for every new position."""
	return frappe.get_all(
		"Borgel Cost Group",
		filters={"disabled": 0},
		fields=["name", "cost_group_no", "cost_type", "title_de", "title_en"],
		order_by="cost_group_no asc",
	)


@frappe.whitelist()
def make_quotation(source_name: str) -> str:
	"""Create a draft quotation from the calculation; groups become the LV group of their positions."""
	calc = frappe.get_doc("Borgel Calculation", source_name)
	calc.check_permission("read")
	frappe.has_permission("Quotation", "create", throw=True)
	if not calc.customer:
		frappe.throw(_("Choose a customer before creating the quotation."))
	positions = [r for r in calc.positions if r.row_type != "Group"]
	if not positions:
		frappe.throw(_("The calculation has no positions."))

	default_item = frappe.db.get_single_value("Borgel Calculation Settings", "default_item")
	quotation = frappe.new_doc("Quotation")
	quotation.update(
		{
			"quotation_to": "Customer",
			"party_name": calc.customer,
			"company": calc.company,
			"transaction_date": frappe.utils.today(),
			"currency": calc.currency,
			"language": calc.language,
			"borgel_calculation": calc.name,
			"borgel_calculation_no": calc.name,
			"borgel_is_addendum": calc.is_addendum,
			"borgel_main_order": calc.main_order,
			"borgel_addendum_no": calc.addendum_no,
		}
	)
	groups = {r.oz: r.short_text for r in calc.positions if r.row_type == "Group" and r.oz}
	for row in positions:
		item_code = row.item or default_item
		if not item_code:
			frappe.throw(
				_("Position {0} has no item. Set an item or the default item in Borgel Calculation Settings.").format(
					row.oz or row.idx
				)
			)
		group_oz = next((oz for oz in sorted(groups, key=len, reverse=True) if row.oz.startswith(f"{oz}.")), None)
		quotation.append(
			"items",
			{
				"item_code": item_code,
				"item_name": row.short_text,
				"description": row.long_text or row.short_text,
				"qty": row.qty,
				"uom": row.uom or frappe.db.get_value("Item", item_code, "stock_uom"),
				"conversion_factor": 1,
				"rate": row.unit_price,
				"borgel_oz": row.oz,
				"borgel_show_long_text": row.show_long_text,
				"borgel_cost_group": row.main_cost_group,
				"borgel_lv_group": f"{group_oz} {groups[group_oz]}" if group_oz else None,
			},
		)
	quotation.run_method("set_missing_values")
	quotation.run_method("calculate_taxes_and_totals")
	# set_missing_values fetches item data; keep the texts and prices of the calculation
	for item, row in zip(quotation.items, positions):
		item.item_name = row.short_text
		item.description = row.long_text or row.short_text
		item.rate = row.unit_price
	quotation.insert()

	calc.db_set({"quotation": quotation.name, "status": "Quoted"})
	return quotation.name
