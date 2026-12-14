"""Integration tests for the purchasing flow: customer order -> RFQ per cost group -> price comparison -> award.

Run: bench --site <staging site> run-tests --module borgel_erp.borgel_einkauf.test_purchasing
"""

import frappe
from frappe import _
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, nowdate

from borgel_erp.borgel_einkauf.purchasing import (
	award_supplier_quotation,
	get_items_for_rfq,
	get_price_comparison,
	make_rfqs_from_sales_order,
)


PREFIX = "_BT "


class TestPurchasing(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = frappe.db.get_single_value("Global Defaults", "default_company") or frappe.get_all(
			"Company", pluck="name", limit=1
		)[0]
		cls.supplier_roof = _supplier(PREFIX + "Dachbau Lieferant", "de")
		cls.supplier_roof_2 = _supplier(PREFIX + "Roofing Supplies Ltd", "en")
		cls.supplier_insulation = _supplier(PREFIX + "Daemmstoff Handel", "de")
		cls.cg_roof = _cost_group("_BT-01", "Dach Trapezprofile", "Roof trapezoidal sheets", [cls.supplier_roof, cls.supplier_roof_2])
		cls.cg_insulation = _cost_group("_BT-02", "Wärmedämmung", "Thermal insulation", [cls.supplier_insulation])
		cls.cg_empty = _cost_group("_BT-03", "Krane", "Cranes", [])
		cls.item_roof = _item(PREFIX + "Trapezblech", cls.cg_roof)
		cls.item_insulation = _item(PREFIX + "Mineralwolle", cls.cg_insulation)
		cls.item_crane = _item(PREFIX + "Mobilkran", cls.cg_empty)
		cls.customer = _customer(PREFIX + "Kunde Logistikzentrum")

	def _sales_order(self, with_crane=False, submit=True):
		so = frappe.new_doc("Sales Order")
		so.company = self.company
		so.customer = self.customer
		so.transaction_date = nowdate()
		so.delivery_date = add_days(nowdate(), 30)
		rows = [
			("01.01.0010", self.item_roof, 1200, "Trapezblech 135/310, 0,88 mm"),
			("01.01.0020", self.item_roof, 300, "Randabschluss Trapezblech"),
			("01.02.0010", self.item_insulation, 1200, "Mineralwolle WLG 035, 200 mm"),
		]
		if with_crane:
			rows.append(("01.03.0010", self.item_crane, 5, "Mobilkran 60 t"))
		for oz, item, qty, desc in rows:
			so.append(
				"items",
				{"item_code": item, "qty": qty, "rate": 10, "description": desc, "borgel_oz": oz, "delivery_date": so.delivery_date},
			)
		so.insert()
		if submit:
			so.submit()
		return so

	def test_one_rfq_per_cost_group_with_default_suppliers(self):
		so = self._sales_order()
		names = make_rfqs_from_sales_order(so.name)
		self.assertEqual(len(names), 2)

		rfqs = {frappe.db.get_value("Request for Quotation", n, "borgel_cost_group"): frappe.get_doc("Request for Quotation", n) for n in names}
		roof = rfqs[self.cg_roof]
		self.assertEqual(roof.borgel_sales_order, so.name)
		self.assertEqual({s.supplier for s in roof.suppliers}, {self.supplier_roof, self.supplier_roof_2})
		self.assertEqual([i.borgel_oz for i in roof.items], ["01.01.0010", "01.01.0020"])
		self.assertTrue(all(i.borgel_sales_order == so.name and i.borgel_sales_order_item for i in roof.items))

		insulation = rfqs[self.cg_insulation]
		self.assertEqual([s.supplier for s in insulation.suppliers], [self.supplier_insulation])
		self.assertEqual(insulation.items[0].qty, 1200)

		flags = {row["oz"]: row["already_requested"] for row in get_items_for_rfq(so.name)}
		self.assertTrue(all(flags.values()))

	def test_cost_group_without_suppliers_is_rejected(self):
		so = self._sales_order(with_crane=True)
		with self.assertRaises(frappe.ValidationError):
			make_rfqs_from_sales_order(so.name)
		self.assertFalse(frappe.db.exists("Request for Quotation", {"borgel_sales_order": so.name}))

	def test_explicit_suppliers_in_single_rfq(self):
		so = self._sales_order(with_crane=True)
		names = make_rfqs_from_sales_order(so.name, group_by_cost_group=0, suppliers=[self.supplier_roof])
		self.assertEqual(len(names), 1)
		rfq = frappe.get_doc("Request for Quotation", names[0])
		self.assertEqual(len(rfq.items), 4)
		self.assertEqual([s.supplier for s in rfq.suppliers], [self.supplier_roof])

	def test_selected_items_only(self):
		so = self._sales_order()
		first = so.items[0].name
		names = make_rfqs_from_sales_order(so.name, items=[first])
		self.assertEqual(len(names), 1)
		rfq = frappe.get_doc("Request for Quotation", names[0])
		self.assertEqual([i.borgel_sales_order_item for i in rfq.items], [first])

	def test_draft_customer_order_is_rejected(self):
		so = self._sales_order(submit=False)
		with self.assertRaises(frappe.ValidationError):
			make_rfqs_from_sales_order(so.name)

	def test_price_comparison_and_award(self):
		so = self._sales_order()
		rfq_name = next(
			n for n in make_rfqs_from_sales_order(so.name)
			if frappe.db.get_value("Request for Quotation", n, "borgel_cost_group") == self.cg_roof
		)
		rfq = frappe.get_doc("Request for Quotation", rfq_name)
		rfq.submit()

		# supplier 1 cheaper on position 1, supplier 2 cheaper on position 2 and in total
		sq1 = _quote(rfq.name, self.supplier_roof, [20.0, 9.0])
		sq2 = _quote(rfq.name, self.supplier_roof_2, [21.0, 5.0])

		cmp = get_price_comparison(rfq.name)
		self.assertEqual(cmp["suppliers"], [self.supplier_roof, self.supplier_roof_2])
		best = {r["oz"]: r["best_supplier"] for r in cmp["rows"]}
		self.assertEqual(best["01.01.0010"], self.supplier_roof)
		self.assertEqual(best["01.01.0020"], self.supplier_roof_2)
		self.assertAlmostEqual(cmp["totals"][self.supplier_roof], 1200 * 20 + 300 * 9)
		self.assertAlmostEqual(cmp["totals"][self.supplier_roof_2], 1200 * 21 + 300 * 5)
		self.assertEqual(cmp["best_total_supplier"], self.supplier_roof)

		from borgel_erp.borgel_einkauf.report.borgel_price_comparison.borgel_price_comparison import execute

		columns, rows, _msg = execute({"request_for_quotation": rfq.name})
		self.assertEqual(len(rows), 3)  # 2 positions + total row
		self.assertTrue(rows[-1]["is_total_row"])

		po_name = award_supplier_quotation(sq1.name)
		po = frappe.get_doc("Purchase Order", po_name)
		self.assertEqual(po.supplier, self.supplier_roof)
		self.assertEqual(po.docstatus, 0)
		self.assertEqual([i.borgel_oz for i in po.items], ["01.01.0010", "01.01.0020"])
		self.assertTrue(all(i.borgel_sales_order == so.name for i in po.items))
		self.assertEqual(po.items[0].rate, 20.0)

		with self.assertRaises(frappe.ValidationError):
			award_supplier_quotation(sq1.name)
		with self.assertRaises(frappe.ValidationError):
			award_supplier_quotation(_quote(rfq.name, self.supplier_roof_2, [1.0, 1.0], submit=False).name)

	def test_german_and_english_ui_strings(self):
		original = frappe.local.lang
		try:
			frappe.local.lang = "de"
			frappe.translate.clear_cache()
			self.assertEqual(_("Price Comparison"), "Preisspiegel")
			self.assertEqual(_("Cost Group"), "Kostengruppe")
			frappe.local.lang = "en"
			self.assertEqual(_("Price Comparison"), "Price Comparison")
		finally:
			frappe.local.lang = original

	def test_document_language_is_mandatory_on_business_partners(self):
		for dt in ("Customer", "Supplier"):
			self.assertTrue(frappe.get_meta(dt).get_field("language").reqd)

	def test_cost_group_title_by_language(self):
		cg = frappe.get_doc("Borgel Cost Group", self.cg_insulation)
		self.assertEqual(cg.get_title("en"), "Thermal insulation")
		self.assertEqual(cg.get_title("de"), "Wärmedämmung")


def _quote(rfq_name, supplier, rates, submit=True):
	from erpnext.buying.doctype.request_for_quotation.request_for_quotation import (
		make_supplier_quotation_from_rfq,
	)

	sq = make_supplier_quotation_from_rfq(rfq_name, for_supplier=supplier)
	for row, rate in zip(sq.items, rates, strict=True):
		row.rate = rate
	sq.insert()
	if submit:
		sq.submit()
	return sq


def _supplier(name, language):
	if not frappe.db.exists("Supplier", name):
		frappe.get_doc(
			{"doctype": "Supplier", "supplier_name": name, "supplier_group": _first("Supplier Group", {"is_group": 0}), "language": language}
		).insert()
	return name


def _customer(name):
	if not frappe.db.exists("Customer", name):
		frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": name,
				"customer_group": _first("Customer Group", {"is_group": 0}),
				"territory": _first("Territory", {"is_group": 0}),
				"language": "de",
			}
		).insert()
	return name


def _cost_group(no, title_de, title_en, suppliers):
	if not frappe.db.exists("Borgel Cost Group", no):
		frappe.get_doc(
			{
				"doctype": "Borgel Cost Group",
				"cost_group_no": no,
				"title_de": title_de,
				"title_en": title_en,
				"cost_type": "Material",
				"default_suppliers": [{"supplier": s} for s in suppliers],
			}
		).insert()
	return no


def _item(code, cost_group):
	if not frappe.db.exists("Item", code):
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": code,
				"item_name": code,
				"item_group": _first("Item Group", {"is_group": 0}),
				"stock_uom": "Nos",
				"is_stock_item": 0,
				"is_sales_item": 1,
				"is_purchase_item": 1,
				"borgel_cost_group": cost_group,
			}
		).insert()
	return code


def _first(doctype, filters=None):
	return frappe.get_all(doctype, filters=filters or {}, pluck="name", order_by="creation asc", limit=1)[0]
