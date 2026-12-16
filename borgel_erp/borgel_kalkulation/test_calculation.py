import frappe
from frappe.tests import IntegrationTestCase

from borgel_erp.borgel_einkauf.test_purchasing import _customer, _first
from borgel_erp.borgel_kalkulation.doctype.borgel_calculation.borgel_calculation import make_quotation
from borgel_erp.borgel_kalkulation.formula import evaluate
from borgel_erp.borgel_kalkulation.setup import COST_GROUPS, install

PREFIX = "_BK "


def _company():
	return _first("Company")


def _calc(positions, costs=(), measurements=(), **kw):
	"""positions: list of dicts (oz, short_text, row_type, qty, uom, price_mode, key)."""
	doc = frappe.new_doc("Borgel Calculation")
	doc.update({"title": PREFIX + "Halle", "company": _company(), "customer": kw.pop("customer", None)})
	for k, v in kw.items():
		doc.set(k, v)
	for p in positions:
		p = dict(p)
		p["pos_id"] = p.pop("key", None) or frappe.generate_hash(length=10)
		doc.append("positions", p)
	for c in costs:
		doc.append("costs", dict(c))
	for m in measurements:
		doc.append("measurements", dict(m))
	return doc


class TestCalculation(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		install()

	def test_cost_groups_installed_with_cost_types(self):
		self.assertEqual(len(COST_GROUPS), 31)
		counts = {}
		for no, cost_type, *_ in COST_GROUPS:
			self.assertEqual(frappe.db.get_value("Borgel Cost Group", no, "cost_type"), cost_type)
			counts[cost_type] = counts.get(cost_type, 0) + 1
		self.assertEqual(
			counts, {"Labour": 4, "Subcontracting": 10, "Material": 12, "Equipment": 4, "Other": 1}
		)
		install()  # idempotent
		self.assertEqual(frappe.db.count("Borgel Cost Group", {"cost_group_no": ("in", [c[0] for c in COST_GROUPS])}), 31)

	def test_legacy_numbers_merge_into_moss_accounts(self):
		# a site from the first Phase 2 build still has "05"; its links must follow to 3205
		frappe.get_doc({"doctype": "Borgel Cost Group", "cost_group_no": "05", "cost_type": "Subcontracting",
		                "title_de": "Montage", "title_en": "Installation"}).insert()
		calc = _calc([{"oz": "1", "short_text": "Alt", "qty": 1, "uom": "Nos", "key": "l"}],
		             costs=[{"pos_id": "l", "cost_group": "05", "qty": 1, "rate": 10}])
		calc.insert()
		install()
		self.assertFalse(frappe.db.exists("Borgel Cost Group", "05"))
		calc.reload()
		self.assertEqual(calc.costs[0].cost_group, "3205")
		self.assertEqual(calc.positions[0].main_cost_group, "3205")

	def test_unit_price_from_cost_lines_and_surcharge(self):
		# Plancraft rule: 43.60 cost with 25 % surcharge gives 54.50
		doc = _calc(
			[{"oz": "5", "short_text": "Dach", "row_type": "Group"},
			 {"oz": "5.1", "short_text": "Trapezprofil", "qty": 10, "uom": "Nos", "key": "p1"}],
			costs=[{"pos_id": "p1", "cost_group": "3206", "qty": 1, "rate": 30},
			       {"pos_id": "p1", "cost_group": "3214", "qty": 1, "rate": 13.6}],
		)  # both groups use the master data default of 25 %
		doc.insert()
		pos = doc.positions[1]
		self.assertEqual(pos.unit_cost, 43.6)
		self.assertEqual(pos.unit_price, 54.5)
		self.assertEqual(pos.amount, 545)
		self.assertEqual(pos.main_cost_group, "3206")
		self.assertEqual(doc.positions[0].amount, 545)  # group sum
		self.assertEqual(doc.total_material, 436)
		self.assertEqual(doc.net_total, 545)
		self.assertEqual(doc.total_surcharge, 109)
		self.assertEqual(doc.margin_percent, 20)
		self.assertTrue(doc.name.startswith("KALK-"))

	def test_surcharge_overridden_per_cost_group_and_total_mode(self):
		doc = _calc(
			[{"oz": "1", "short_text": "Montage pauschal", "qty": 4, "uom": "Nos", "price_mode": "Total", "key": "t"}],
			costs=[{"pos_id": "t", "cost_group": "3205", "qty": 1, "rate": 1000},   # overridden: +10 %
			       {"pos_id": "t", "cost_group": "3218", "qty": 2, "rate": 500}],   # overridden: +0 %
			surcharges=[{"cost_group": "3205", "surcharge_percent": 10},
			            {"cost_group": "3218", "surcharge_percent": 0}],
		)
		doc.insert()
		self.assertEqual([(r.cost_group, r.default_percent, r.surcharge_percent) for r in doc.surcharges],
		                 [("3205", 25, 10), ("3218", 25, 0)])
		self.assertEqual([c.surcharge_percent for c in doc.costs], [10, 0])
		pos = doc.positions[0]
		self.assertEqual(pos.amount, 2100)
		self.assertEqual(pos.unit_price, 525)
		self.assertEqual(doc.total_subcontracting, 1000)
		self.assertEqual(doc.total_equipment, 1000)

	def test_surcharge_defaults_from_master_data(self):
		self.assertEqual(frappe.db.get_value("Borgel Cost Group", "3209", "surcharge_percent"), 25)
		frappe.db.set_value("Borgel Cost Group", "3213", "surcharge_percent", 30)
		frappe.clear_document_cache("Borgel Cost Group", "3213")
		doc = _calc(
			[{"oz": "1", "short_text": "Wand", "qty": 1, "uom": "Nos", "key": "w"}],
			costs=[{"pos_id": "w", "cost_group": "3209", "rate": 100}, {"pos_id": "w", "cost_group": "3213", "rate": 10}],
		)
		doc.insert()
		self.assertEqual({r.cost_group: r.surcharge_percent for r in doc.surcharges}, {"3209": 25, "3213": 30})
		self.assertEqual(doc.positions[0].unit_price, 138)  # 100 * 1.25 + 10 * 1.30

		# override for this calculation only; master data stays
		doc.surcharges[0].surcharge_percent = 40
		doc.save()
		self.assertEqual(doc.positions[0].unit_price, 153)
		self.assertEqual(frappe.db.get_value("Borgel Cost Group", "3209", "surcharge_percent"), 25)

		# a group no longer used drops out unless it was overridden
		doc.costs = [c for c in doc.costs if c.cost_group == "3209"]
		doc.save()
		self.assertEqual([r.cost_group for r in doc.surcharges], ["3209"])
		frappe.db.set_value("Borgel Cost Group", "3213", "surcharge_percent", 25)

	def test_measurement_sets_quantity(self):
		doc = _calc(
			[{"oz": "1", "short_text": "Wand", "qty": 1, "uom": "Nos", "key": "m"}],
			costs=[{"pos_id": "m", "cost_group": "3208", "qty": 1, "rate": 10}],
			measurements=[{"pos_id": "m", "description": "Achse A", "formula": "2*(12,5+3)"},
			              {"pos_id": "m", "description": "Abzug Tor", "formula": "-4x2"}],
		)
		doc.insert()
		self.assertEqual(doc.measurements[0].result, 31)
		self.assertEqual(doc.positions[0].qty, 23)
		self.assertTrue(doc.positions[0].from_measurement)
		self.assertEqual(doc.positions[0].amount, 287.5)  # 23 x 10 + 25 % default surcharge

	def test_formula_rejects_code(self):
		self.assertEqual(evaluate("10/4"), 2.5)
		for bad in ("__import__('os')", "2**100", "a+1", "", "1/0"):
			with self.assertRaises(frappe.ValidationError):
				evaluate(bad)

	def test_duplicate_oz_and_orphan_lines_rejected(self):
		doc = _calc([{"oz": "1", "short_text": "A"}, {"oz": "1", "short_text": "B"}])
		self.assertRaises(frappe.ValidationError, doc.insert)
		doc = _calc([{"oz": "1", "short_text": "A", "key": "a"}],
		            costs=[{"pos_id": "zzz", "cost_group": "3206", "rate": 1}])
		self.assertRaises(frappe.ValidationError, doc.insert)

	def test_quotation_from_calculation(self):
		customer = _customer(PREFIX + "Kunde")
		doc = _calc(
			[{"oz": "2", "short_text": "Wand", "row_type": "Group"},
			 {"oz": "2.1", "short_text": "Sandwich", "long_text": "Sandwichelement 120 mm", "qty": 100,
			  "uom": "Nos", "key": "s"},
			 {"oz": "2.2", "short_text": "Kantteil", "qty": 10, "uom": "Nos", "key": "k"}],
			costs=[{"pos_id": "s", "cost_group": "3209", "rate": 40}, {"pos_id": "k", "cost_group": "3213", "rate": 8}],
			customer=customer,
		)
		doc.insert()
		name = make_quotation(doc.name)
		q = frappe.get_doc("Quotation", name)
		self.assertEqual(q.borgel_calculation_no, doc.name)
		self.assertEqual(q.borgel_calculation, doc.name)
		self.assertEqual(len(q.items), 2)
		self.assertEqual(q.items[0].borgel_oz, "2.1")
		self.assertEqual(q.items[0].item_name, "Sandwich")
		self.assertEqual(q.items[0].description, "Sandwichelement 120 mm")
		self.assertEqual(q.items[0].rate, 50)
		self.assertEqual(q.items[0].borgel_lv_group, "2 Wand")
		self.assertEqual(q.items[0].borgel_cost_group, "3209")
		self.assertEqual(q.net_total, doc.net_total)
		self.assertEqual(frappe.db.get_value("Borgel Calculation", doc.name, "status"), "Quoted")

	def test_addendum_joins_main_project(self):
		from erpnext.selling.doctype.quotation.quotation import make_sales_order

		customer = _customer(PREFIX + "Kunde NT")

		def order(addendum_of=None):
			calc = _calc(
				[{"oz": "1", "short_text": "Leistung", "qty": 1, "uom": "Nos", "key": "x"}],
				costs=[{"pos_id": "x", "cost_group": "3205", "rate": 100}],
				customer=customer,
				is_addendum=1 if addendum_of else 0,
				main_order=addendum_of,
			)
			calc.insert()
			quotation = frappe.get_doc("Quotation", make_quotation(calc.name))
			quotation.submit()
			so = make_sales_order(quotation.name)
			so.delivery_date = frappe.utils.add_days(frappe.utils.today(), 30)
			so.insert()
			so.submit()
			return calc, so

		_, main = order()
		main.reload()
		self.assertTrue(main.project)
		calc1, nt1 = order(addendum_of=main.name)
		calc2, nt2 = order(addendum_of=main.name)
		self.assertEqual(calc1.addendum_no, 1)
		self.assertEqual(calc2.addendum_no, 2)
		self.assertEqual(nt1.borgel_is_addendum, 1)
		self.assertEqual(nt1.borgel_main_order, main.name)
		self.assertEqual(nt2.borgel_addendum_no, 2)
		self.assertEqual(nt1.project, main.project)
		self.assertEqual(frappe.db.count("Project", {"sales_order": nt1.name}), 0)
		self.assertEqual(frappe.db.get_value("Borgel Calculation", calc1.name, "status"), "Ordered")
