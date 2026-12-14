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
		"roof": _cost_group("3228", "Dach Trapezprofile", "Roof trapezoidal sheets", "Material", [sup["roof_a"], sup["roof_b"]]),
		"insul": _cost_group("3229", "Wärmedämmung", "Thermal insulation", "Material", [sup["insul"], sup["insul_b"]]),
		"crane": _cost_group("3240", "Krane", "Cranes", "Equipment", [sup["crane"]]),
		"facade": _cost_group("3231", "Fassade Sandwichelemente", "Facade sandwich panels", "Material", [sup["facade"]]),
	}
	items = {
		"trapez": _item("TRAPEZ-135-088", "Trapezblech 135/310, 0,88 mm", "m²", cg["roof"]),
		"rand": _item("RAND-TRAPEZ", "Randabschluss Trapezblech", "m", cg["roof"]),
		"mw": _item("MW-035-200", "Mineralwolle WLG 035, 200 mm", "m²", cg["insul"]),
		"kran": _item("KRAN-60T", "Mobilkran 60 t inkl. Bediener", "Tag", cg["crane"]),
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
	frappe.db.commit()
	return results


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
