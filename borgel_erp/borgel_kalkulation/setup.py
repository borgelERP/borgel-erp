"""Master data for the calculation: the 30 cost groups, the item for LV positions, custom fields.

Cost groups and their cost types follow the calculation grid used in Plancraft (internal calculation,
14.12.2026). Numbers 01-30 keep the order of that grid.
"""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

COST_GROUPS = [
	("01", "Labour", "Bauleitung", "Site management"),
	("02", "Labour", "Projektleitung", "Project management"),
	("03", "Labour", "Statik", "Structural analysis"),
	("04", "Labour", "Werkplanung", "Shop drawings"),
	("05", "Subcontracting", "Montage", "Installation"),
	("06", "Material", "Dach Trapezprofile", "Roof trapezoidal sheets"),
	("07", "Material", "Dach Sandwichelemente", "Roof sandwich panels"),
	("08", "Material", "Wand Trapezprofile", "Wall trapezoidal sheets"),
	("09", "Material", "Wand Sandwichprofile", "Wall sandwich panels"),
	("10", "Material", "Wand Kassettenprofile", "Wall liner trays"),
	("11", "Material", "Sonderprofile", "Special profiles"),
	("12", "Material", "Wärmedämmung", "Thermal insulation"),
	("13", "Material", "Kantprofile", "Flashings"),
	("14", "Material", "Befestigungsmittel", "Fasteners"),
	("15", "Material", "Montagezubehör", "Installation accessories"),
	("16", "Equipment", "Absturzsicherung", "Fall protection"),
	("17", "Equipment", "Baustelleneinrichtung", "Site setup"),
	("18", "Equipment", "Krane", "Cranes"),
	("19", "Equipment", "Arbeitsbühnen", "Aerial work platforms"),
	("20", "Subcontracting", "Netze / Gerüste", "Nets / scaffolding"),
	("21", "Subcontracting", "Dachabdichtung", "Roof waterproofing"),
	("22", "Subcontracting", "Dachentwässerung", "Roof drainage"),
	("23", "Subcontracting", "Dachlichtsysteme", "Rooflight systems"),
	("24", "Subcontracting", "Türen + Tore", "Doors and gates"),
	("25", "Material", "Lüfter + Lamellen", "Ventilators and louvres"),
	("26", "Material", "Sonstige Einbauten", "Other installations"),
	("27", "Subcontracting", "Stahlbau", "Structural steelwork"),
	("28", "Subcontracting", "SF-Fremdleistung", "Subcontracted services (SF)"),
	("29", "Subcontracting", "Entsorgung", "Disposal"),
	("30", "Other", "Sonstiges", "Miscellaneous"),
]

LV_ITEM = "LV-POS"

ADDENDUM_FIELDS = [
	{"fieldname": "borgel_is_addendum", "fieldtype": "Check", "label": "Is Addendum", "insert_after": "order_type",
	 "allow_on_submit": 0, "print_hide": 1},
	{"fieldname": "borgel_main_order", "fieldtype": "Link", "options": "Sales Order", "label": "Main Order",
	 "insert_after": "borgel_is_addendum", "depends_on": "borgel_is_addendum",
	 "mandatory_depends_on": "borgel_is_addendum", "print_hide": 1},
	{"fieldname": "borgel_addendum_no", "fieldtype": "Int", "label": "Addendum No.",
	 "insert_after": "borgel_main_order", "depends_on": "borgel_is_addendum", "read_only": 1},
]
LV_GROUP_FIELD = {"fieldname": "borgel_lv_group", "fieldtype": "Data", "label": "LV Group",
                  "insert_after": "borgel_oz", "read_only": 1}


def custom_fields() -> dict:
	sales_invoice_header = [dict(f) for f in ADDENDUM_FIELDS]
	sales_invoice_header[0]["insert_after"] = "is_return"
	return {
		"Quotation": [
			{"fieldname": "borgel_calculation", "fieldtype": "Link", "options": "Borgel Calculation",
			 "label": "Calculation", "insert_after": "borgel_calculation_no", "read_only": 1, "print_hide": 1},
			*ADDENDUM_FIELDS,
		],
		"Sales Order": ADDENDUM_FIELDS,
		"Sales Invoice": sales_invoice_header,
		"Quotation Item": [LV_GROUP_FIELD],
		"Sales Order Item": [LV_GROUP_FIELD],
		"Sales Invoice Item": [
			{"fieldname": "borgel_oz", "fieldtype": "Data", "label": "Position No. (OZ)", "insert_after": "item_code",
			 "in_list_view": 1, "columns": 1},
			LV_GROUP_FIELD,
		],
	}


def install():
	install_custom_fields()
	install_cost_groups()
	install_lv_item()


def install_custom_fields():
	fields = custom_fields()
	for rows in fields.values():
		for row in rows:
			row["module"] = "Borgel Kalkulation"
	create_custom_fields(fields, ignore_validate=True, update=True)


def install_cost_groups():
	for no, cost_type, title_de, title_en in COST_GROUPS:
		if frappe.db.exists("Borgel Cost Group", no):
			continue
		frappe.get_doc(
			{"doctype": "Borgel Cost Group", "cost_group_no": no, "cost_type": cost_type,
			 "title_de": title_de, "title_en": title_en}
		).insert(ignore_permissions=True)


def install_lv_item():
	if not frappe.db.exists("Item", LV_ITEM):
		group = "Services" if frappe.db.exists("Item Group", "Services") else frappe.db.get_value(
			"Item Group", {"is_group": 0}, "name"
		)
		if not group:  # site without setup wizard yet
			return
		frappe.get_doc(
			{"doctype": "Item", "item_code": LV_ITEM, "item_name": "LV-Position", "item_group": group,
			 "stock_uom": "Nos", "is_stock_item": 0, "include_item_in_manufacturing": 0,
			 "description": "Position aus einer Borgel-Kalkulation"}
		).insert(ignore_permissions=True)
	if not frappe.db.get_single_value("Borgel Calculation Settings", "default_item"):
		frappe.db.set_single_value("Borgel Calculation Settings", "default_item", LV_ITEM)
