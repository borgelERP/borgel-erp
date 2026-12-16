"""Sample company (Mustergesellschaft) for staging and training: invented master data and documents.

bench --site <staging site> execute borgel_erp.borgel_einkauf.demo.create
Never run on production.
"""

import frappe
from frappe.utils import add_days, nowdate

from borgel_erp.borgel_einkauf.purchasing import get_price_comparison, make_rfqs_from_sales_order


DEMO_COMPANY = "Muster Fassadenbau GmbH"
DEMO_ABBR = "MFB"


def create():
	"""Sample company with invented master data and a full document chain per project:
	quotation (calculation no.) -> customer order (project no.) -> RFQs per cost group
	-> supplier quotations -> price comparison -> purchase order.
	One German and one English-speaking customer show the bilingual documents."""
	if frappe.conf.get("borgel_environment") == "production":
		frappe.throw("Demo data is not allowed on production.")

	from borgel_erp.borgel_kalkulation.setup import install

	install()  # 30 cost groups, LV item, custom fields
	company = _company(DEMO_COMPANY, DEMO_ABBR)
	sup = {
		"roof_a": _supplier("Dachprofile Nord GmbH", "de"),
		"roof_b": _supplier("Northern Roofing Ltd", "en"),
		"insul": _supplier("Dämmtechnik West GmbH", "de"),
		"insul_b": _supplier("Isolierwerk Mitte GmbH", "de"),
		"crane": _supplier("Kranverleih Süd GmbH", "de"),
		"facade": _supplier("Fassadenelemente Ost GmbH", "de"),
	}
	cg = {
		"roof": _cost_group("3206", "Dach Trapezprofile", "Roof trapezoidal sheets", "Material", [sup["roof_a"], sup["roof_b"]]),
		"insul": _cost_group("3212", "Wärmedämmung", "Thermal insulation", "Material", [sup["insul"], sup["insul_b"]]),
		"crane": _cost_group("3218", "Krane", "Cranes", "Equipment", [sup["crane"]]),
		"facade": _cost_group("3209", "Wand Sandwichprofile", "Wall sandwich panels", "Material", [sup["facade"]]),
	}
	_retire_old_demo_groups(cg)
	_rename_day_uom()
	items = {
		"trapez": _item("TRAPEZ-135-088", "Trapezblech 135/310, 0,88 mm", "m²", cg["roof"]),
		"rand": _item("RAND-TRAPEZ", "Randabschluss Trapezblech", "m", cg["roof"]),
		"mw": _item("MW-035-200", "Mineralwolle WLG 035, 200 mm", "m²", cg["insul"]),
		"kran": _item("KRAN-60T", "Mobilkran 60 t inkl. Bediener", "Tage", cg["crane"]),
		"sandwich": _item("SW-PANEL-120", "Sandwichelement Wand 120 mm, RAL 9006", "m²", cg["facade"]),
	}
	results = []
	results.append(
		_project_chain(
			company,
			_customer("Logistikzentrum Beispiel GmbH", "de"),
			[
				("01.01.0010", items["trapez"], 4200, 38.5),
				("01.01.0020", items["rand"], 640, 21.0),
				("01.02.0010", items["mw"], 4200, 24.9),
				("01.03.0010", items["kran"], 6, 1450.0),
			],
			quotes={cg["roof"]: {sup["roof_a"]: [27.80, 14.20], sup["roof_b"]: [26.90, 16.50]},
				cg["insul"]: {sup["insul"]: [15.40], sup["insul_b"]: [14.95]}},
			award=cg["roof"],
		)
	)
	results.append(
		_project_chain(
			company,
			_customer("Northern Logistics Ltd", "en"),
			[
				("01.01.0010", items["sandwich"], 2600, 64.0),
				("01.02.0010", items["kran"], 4, 1450.0),
			],
			quotes={cg["facade"]: {sup["facade"]: [49.30]}},
			award=cg["facade"],
		)
	)
	results.append(_calculation_demo(company, "Logistikzentrum Beispiel GmbH", results[0]["sales_order"], items))
	frappe.db.commit()
	return results


OLD_DEMO_GROUPS = {"3240": "crane"}  # 3228/3229/3231 are real cost groups now (Moss accounts)


def _rename_day_uom():
	# "Tag" collides with Frappe's own word "Tag" (= keyword) and is shown as "Schlagwort" in German
	if frappe.db.exists("UOM", "Tag") and not frappe.db.exists("UOM", "Tage"):
		frappe.rename_doc("UOM", "Tag", "Tage", force=True)


def _retire_old_demo_groups(cg):
	"""Phase 1 demo used 3240 for cranes; move its items to 3218 and disable it."""
	for old, key in OLD_DEMO_GROUPS.items():
		if not frappe.db.exists("Borgel Cost Group", old):
			continue
		for item in frappe.get_all("Item", {"borgel_cost_group": old}, pluck="name"):
			frappe.db.set_value("Item", item, "borgel_cost_group", cg[key])
		frappe.db.set_value("Borgel Cost Group", old, "disabled", 1)


def _calculation_demo(company, customer, main_order, items):
	"""Calculation with groups, cost lines, measurement and surcharges -> quotation; plus an addendum
	to the first order that joins its project."""
	from erpnext.selling.doctype.quotation.quotation import make_sales_order

	from borgel_erp.borgel_kalkulation.doctype.borgel_calculation.borgel_calculation import make_quotation

	for uom in ("Stk", "psch"):
		if not frappe.db.exists("UOM", uom):
			frappe.get_doc({"doctype": "UOM", "uom_name": uom}).insert()

	def calc(title, positions, **kw):
		doc = frappe.new_doc("Borgel Calculation")
		doc.update({"title": title, "company": company, "customer": customer})
		# master data default is 25 %; this calculation prices installation, cranes and site setup lower
		for group, percent in (("3205", 15), ("3223", 15), ("3218", 10), ("3217", 10), ("3202", 0), ("3204", 0)):
			doc.append("surcharges", {"cost_group": group, "surcharge_percent": percent})
		doc.update(kw)
		for oz, text, qty, uom, mode, item, costs, measure in positions:
			key = frappe.generate_hash(length=10)
			doc.append("positions", {"oz": oz, "short_text": text, "row_type": "Group" if qty is None else "Position",
				"qty": qty, "uom": uom, "price_mode": mode or "Unit", "item": item, "pos_id": key,
				"long_text": None if qty is None else text})
			for group, rate, description in costs:
				doc.append("costs", {"pos_id": key, "cost_group": group, "qty": 1, "rate": rate, "description": description})
			for description, formula in measure:
				doc.append("measurements", {"pos_id": key, "description": description, "formula": formula})
		doc.insert()
		return doc

	main = calc(
		"Logistikzentrum Beispiel – Gebäudehülle Halle 1+2",
		[
			("1", "Dach", None, None, None, None, [], []),
			("1.1", "Trapezblech 135/310, 0,88 mm, verlegen", 0, "m²", "Unit", items["trapez"],
				[("3206", 27.80, "Trapezblech"), ("3214", 2.10, "Setzbolzen"), ("3205", 9.50, "Montagekolonne")],
				[("Halle 1", "60*35"), ("Halle 2", "60*35")]),
			("1.2", "Mineralwolle WLG 035, 200 mm", 4200, "m²", "Unit", items["mw"],
				[("3212", 14.95, "Dämmung"), ("3205", 3.20, "Verlegen")], []),
			("2", "Wand", None, None, None, None, [], []),
			("2.1", "Sandwichelement Wand 120 mm, RAL 9006", 0, "m²", "Unit", items["sandwich"],
				[("3209", 49.30, "Element"), ("3213", 4.20, "Kantteile anteilig"), ("3205", 11.00, "Montage")],
				[("Längsseiten", "2*60*12"), ("Giebel", "2*35*12"), ("Abzug Tore", "-4*(5*5)")]),
			("2.2", "Mobilkran 60 t inkl. Bediener", 6, "Tage", "Unit", items["kran"], [("3218", 1450, "Kran")], []),
			("3", "Baustelle und Planung", None, None, None, None, [], []),
			("3.1", "Baustelleneinrichtung, Projektleitung und Werkplanung", 1, "psch", "Total", None,
				[("3217", 4500, "Container, Strom, Zaun"), ("3202", 6000, "Projektleitung"), ("3204", 3500, "Werkplanung")], []),
		],
	)
	quotation = make_quotation(main.name)

	addendum = calc(
		"Nachtrag 1 – zusätzliche Lichtkuppeln",
		[
			("N1", "Nachtrag Dachlicht", None, None, None, None, [], []),
			("N1.1", "Lichtkuppel 1,2 x 2,4 m inkl. Aufsetzkranz", 8, "Stk", "Unit", None,
				[("3223", 1850, "Lichtkuppel"), ("3205", 240, "Einbau")], []),
		],
		is_addendum=1, main_order=main_order,
	)
	nt_quotation = frappe.get_doc("Quotation", make_quotation(addendum.name))
	nt_quotation.submit()
	nt_order = make_sales_order(nt_quotation.name)
	nt_order.delivery_date = add_days(nowdate(), 30)
	for row in nt_order.items:
		row.delivery_date = nt_order.delivery_date
	nt_order.insert()
	nt_order.submit()
	return {"calculation": main.name, "quotation": quotation, "addendum_calculation": addendum.name,
		"addendum_order": nt_order.name, "addendum_project": nt_order.project}


def _project_chain(company, customer, positions, quotes, award):
	from erpnext.selling.doctype.quotation.quotation import make_sales_order

	from borgel_erp.borgel_einkauf.purchasing import award_supplier_quotation

	qtn = frappe.new_doc("Quotation")
	qtn.update({"company": company, "quotation_to": "Customer", "party_name": customer, "transaction_date": nowdate(),
		"valid_till": add_days(nowdate(), 30)})
	for oz, item, qty, rate in positions:
		qtn.append("items", {"item_code": item, "qty": qty, "rate": rate, "borgel_oz": oz})
	qtn.insert()
	qtn.submit()

	so = make_sales_order(qtn.name)
	so.delivery_date = add_days(nowdate(), 45)
	for row in so.items:
		row.delivery_date = so.delivery_date
	so.insert()
	so.submit()
	so.reload()

	rfqs = make_rfqs_from_sales_order(so.name)
	po = None
	for name in rfqs:
		group = frappe.db.get_value("Request for Quotation", name, "borgel_cost_group")
		if group not in quotes:
			continue
		rfq = frappe.get_doc("Request for Quotation", name)
		rfq.submit()
		sqs = {s: _quote(rfq.name, s, rates) for s, rates in quotes[group].items()}
		if group == award:
			cmp = get_price_comparison(rfq.name)
			po = award_supplier_quotation(sqs[cmp["best_total_supplier"]])
	return {"quotation": qtn.name, "calculation_no": qtn.borgel_calculation_no, "sales_order": so.name,
		"project": so.project, "rfqs": rfqs, "purchase_order": po}


def _company(name, abbr):
	if not frappe.db.exists("Company", name):
		frappe.get_doc({"doctype": "Company", "company_name": name, "abbr": abbr, "default_currency": "EUR",
			"country": "Germany", "chart_of_accounts": "Standard"}).insert()
	return name


def _quote(rfq_name, supplier, rates):
	from erpnext.buying.doctype.request_for_quotation.request_for_quotation import make_supplier_quotation_from_rfq

	sq = make_supplier_quotation_from_rfq(rfq_name, for_supplier=supplier)
	for row, rate in zip(sq.items, rates, strict=True):
		row.rate = rate
	sq.insert()
	sq.submit()
	return sq.name


def _supplier(name, language):
	if not frappe.db.exists("Supplier", name):
		group = frappe.get_all("Supplier Group", {"is_group": 0}, pluck="name", limit=1)[0]
		frappe.get_doc({"doctype": "Supplier", "supplier_name": name, "supplier_group": group, "language": language}).insert()
	return name


def _customer(name, language="de"):
	if not frappe.db.exists("Customer", name):
		frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": name,
				"customer_group": frappe.get_all("Customer Group", {"is_group": 0}, pluck="name", limit=1)[0],
				"territory": frappe.get_all("Territory", {"is_group": 0}, pluck="name", limit=1)[0],
				"language": language,
			}
		).insert()
	return name


def _cost_group(no, title_de, title_en, cost_type, suppliers):
	if not frappe.db.exists("Borgel Cost Group", no):
		doc = frappe.new_doc("Borgel Cost Group")
		doc.update({"cost_group_no": no, "title_de": title_de, "title_en": title_en, "cost_type": cost_type})
	else:
		doc = frappe.get_doc("Borgel Cost Group", no)
	known = {d.supplier for d in doc.default_suppliers}
	for s in suppliers:
		if s not in known:
			doc.append("default_suppliers", {"supplier": s})
	doc.save()
	return no


def _item(code, name, uom, cost_group):
	if not frappe.db.exists("UOM", uom):
		frappe.get_doc({"doctype": "UOM", "uom_name": uom}).insert()
	if not frappe.db.exists("Item", code):
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": code,
				"item_name": name,
				"description": name,
				"item_group": frappe.get_all("Item Group", {"is_group": 0}, pluck="name", limit=1)[0],
				"stock_uom": uom,
				"is_stock_item": 0,
				"is_sales_item": 1,
				"is_purchase_item": 1,
				"borgel_cost_group": cost_group,
			}
		).insert()
	return code
