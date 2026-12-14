"""Calculation number on the quotation, project number from the customer order, both linked.

Run: bench --site <staging site> run-tests --module borgel_erp.borgel_erp.test_numbering
"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, nowdate

from borgel_erp.borgel_einkauf.test_purchasing import PREFIX, _cost_group, _customer, _item


class TestNumbering(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = frappe.defaults.get_global_default("company")
		cls.customer = _customer(PREFIX + "Kunde Halle Nord")
		cls.item = _item(PREFIX + "Fassadenpaneel", _cost_group("_BT-10", "Fassade", "Facade", []))

	def _quotation(self):
		qtn = frappe.new_doc("Quotation")
		qtn.update({"company": self.company, "quotation_to": "Customer", "party_name": self.customer, "transaction_date": nowdate()})
		qtn.append("items", {"item_code": self.item, "qty": 100, "rate": 80, "borgel_oz": "02.01.0010"})
		qtn.insert()
		return qtn

	def test_quotation_gets_calculation_number(self):
		qtn = self._quotation()
		self.assertRegex(qtn.borgel_calculation_no, r"^KALK-\d{4}-\d{4}$")
		self.assertNotEqual(self._quotation().borgel_calculation_no, qtn.borgel_calculation_no)

	def test_order_from_quotation_creates_project_with_calculation_number(self):
		from erpnext.selling.doctype.quotation.quotation import make_sales_order

		qtn = self._quotation()
		qtn.submit()
		so = make_sales_order(qtn.name)
		so.delivery_date = add_days(nowdate(), 20)
		for row in so.items:
			row.delivery_date = so.delivery_date
		so.insert()
		self.assertEqual(so.borgel_calculation_no, qtn.borgel_calculation_no)
		self.assertEqual(so.items[0].borgel_oz, "02.01.0010")

		so.submit()
		so.reload()
		self.assertTrue(so.project)
		project = frappe.get_doc("Project", so.project)
		self.assertEqual(project.borgel_calculation_no, qtn.borgel_calculation_no)
		self.assertEqual(project.sales_order, so.name)
		self.assertEqual(project.customer, self.customer)
		self.assertNotEqual(project.name, qtn.borgel_calculation_no)  # two numbers, linked

	def test_order_without_quotation_still_gets_project(self):
		so = frappe.new_doc("Sales Order")
		so.update({"company": self.company, "customer": self.customer, "transaction_date": nowdate(), "delivery_date": add_days(nowdate(), 10)})
		so.append("items", {"item_code": self.item, "qty": 1, "rate": 10, "delivery_date": so.delivery_date})
		so.insert()
		so.submit()
		so.reload()
		self.assertTrue(so.project)
		self.assertFalse(frappe.db.get_value("Project", so.project, "borgel_calculation_no"))

	def test_existing_project_is_kept(self):
		project = frappe.get_doc({"doctype": "Project", "project_name": PREFIX + "Bestehendes Projekt", "company": self.company}).insert()
		so = frappe.new_doc("Sales Order")
		so.update({"company": self.company, "customer": self.customer, "transaction_date": nowdate(), "delivery_date": add_days(nowdate(), 10), "project": project.name})
		so.append("items", {"item_code": self.item, "qty": 1, "rate": 10, "delivery_date": so.delivery_date})
		so.insert()
		so.submit()
		self.assertEqual(frappe.db.get_value("Sales Order", so.name, "project"), project.name)
