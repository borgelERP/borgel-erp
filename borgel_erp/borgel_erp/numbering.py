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


def sales_order_on_submit(doc, method=None):
	"""Assign the project number: create the ERPNext project for the order unless one is linked already."""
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
