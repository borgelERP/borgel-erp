"""Calculation number and project number.

Decision (Niels Borgel, 14.12.2026): two separate numbers, linked.
- Calculation number (KALK-YYYY-####): assigned when a quotation is created; identifies the
  calculation during the offer phase.
- Project number: assigned when the customer order is submitted (ERPNext Project). The project
  keeps the calculation number, so both can be found from either side.
"""

import frappe
from frappe import _
from frappe.model.naming import make_autoname

CALCULATION_SERIES = "KALK-.YYYY.-.####"


def quotation_before_insert(doc, method=None):
	if not doc.get("borgel_calculation_no"):
		doc.borgel_calculation_no = make_autoname(CALCULATION_SERIES, doc=doc)


def quotation_before_validate(doc, method=None):
	# amended quotations (new revision) keep the calculation number of the original
	if doc.get("amended_from") and not doc.get("borgel_calculation_no"):
		doc.borgel_calculation_no = frappe.db.get_value("Quotation", doc.amended_from, "borgel_calculation_no")


def sales_order_validate(doc, method=None):
	validate_addendum(doc)
	if doc.get("borgel_calculation_no"):
		return
	quotations = {row.prevdoc_docname for row in doc.items if row.get("prevdoc_docname")}
	numbers = {
		frappe.db.get_value("Quotation", q, "borgel_calculation_no") for q in quotations
	} - {None, ""}
	if len(numbers) > 1:
		frappe.throw(
			_("Items come from quotations with different calculation numbers: {0}").format(", ".join(sorted(numbers)))
		)
	if numbers:
		doc.borgel_calculation_no = numbers.pop()


def validate_addendum(doc):
	"""Addendum (Nachtrag): belongs to a submitted main order and is numbered per main order."""
	if not doc.get("borgel_is_addendum"):
		doc.borgel_main_order = None
		doc.borgel_addendum_no = None
		return
	if not doc.get("borgel_main_order"):
		frappe.throw(_("An addendum needs the main order it belongs to."))
	if doc.borgel_main_order == doc.name:
		frappe.throw(_("An order cannot be an addendum to itself."))
	main = frappe.db.get_value(
		"Sales Order", doc.borgel_main_order, ["docstatus", "customer", "borgel_is_addendum"], as_dict=True
	)
	if not main or main.docstatus != 1:
		frappe.throw(_("Main order {0} must be submitted.").format(doc.borgel_main_order))
	if main.borgel_is_addendum:
		frappe.throw(_("Order {0} is itself an addendum. Choose the main order.").format(doc.borgel_main_order))
	if main.customer != doc.customer:
		frappe.throw(_("The addendum must have the same customer as the main order."))
	if not doc.get("borgel_addendum_no"):
		others = frappe.get_all(
			"Sales Order",
			filters={"borgel_main_order": doc.borgel_main_order, "docstatus": ("<", 2), "name": ("!=", doc.name)},
			pluck="borgel_addendum_no",
		)
		doc.borgel_addendum_no = max([0, *[o or 0 for o in others]]) + 1
	if not doc.get("project"):
		doc.project = frappe.db.get_value("Sales Order", doc.borgel_main_order, "project")
		for row in doc.items:
			row.project = row.project or doc.project


def sales_order_on_submit(doc, method=None):
	"""Assign the project number: create the ERPNext project for the order unless one is linked already.

	An addendum joins the project of its main order (set in validate)."""
	mark_calculations_ordered(doc)
	if doc.get("project"):
		if doc.get("borgel_calculation_no") and not frappe.db.get_value("Project", doc.project, "borgel_calculation_no"):
			frappe.db.set_value("Project", doc.project, "borgel_calculation_no", doc.borgel_calculation_no)
		return

	project = frappe.new_doc("Project")
	project.project_name = " ".join(
		p for p in (doc.get("borgel_calculation_no") or doc.name, doc.customer_name or doc.customer) if p
	)[:140]
	project.company = doc.company
	project.customer = doc.customer
	project.sales_order = doc.name
	project.expected_start_date = doc.transaction_date
	project.expected_end_date = doc.delivery_date
	project.borgel_calculation_no = doc.get("borgel_calculation_no")
	project.insert(ignore_permissions=True)

	doc.db_set("project", project.name, update_modified=False)
	for row in doc.items:
		if not row.get("project"):
			row.db_set("project", project.name, update_modified=False)
	frappe.msgprint(_("Project {0} created.").format(frappe.bold(project.name)), alert=True, indicator="green")


def mark_calculations_ordered(doc):
	quotations = {row.prevdoc_docname for row in doc.items if row.get("prevdoc_docname")}
	for quotation in quotations:
		calc = frappe.db.get_value("Quotation", quotation, "borgel_calculation")
		if calc:
			frappe.db.set_value("Borgel Calculation", calc, "status", "Ordered", update_modified=False)
