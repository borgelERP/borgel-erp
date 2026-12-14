"""Master data for the calculation: the 31 cost groups, the item for LV positions, custom fields.

Cost group numbers and names are the project cost accounts 3201-3231 that Borgel Elementbau books
incoming invoices to in Moss and DATEV, so planned and actual costs share one key. Cost types follow
the calculation grid used in Plancraft; 3225 (not in Plancraft) counts as subcontracting.
"""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

COST_GROUPS = [
	("3201", "Labour", "Bauleitung", "Site management"),
	("3202", "Labour", "Projektleitung", "Project management"),
	("3203", "Labour", "Statik", "Structural analysis"),
	("3204", "Labour", "Werkplanung", "Shop drawings"),
	("3205", "Subcontracting", "Montage", "Installation"),
	("3206", "Material", "Dach Trapezprofile", "Roof trapezoidal sheets"),
	("3207", "Material", "Dach Sandwichprofile", "Roof sandwich panels"),
	("3208", "Material", "Wand Trapezprofile", "Wall trapezoidal sheets"),
	("3209", "Material", "Wand Sandwichprofile", "Wall sandwich panels"),
	("3210", "Material", "Wand Kassettenprofile", "Wall liner trays"),
	("3211", "Material", "Sonderprofile", "Special profiles"),
	("3212", "Material", "Wärmedämmung", "Thermal insulation"),
	("3213", "Material", "Kantprofile", "Flashings"),
	("3214", "Material", "Befestigungsmittel", "Fasteners"),
	("3215", "Material", "Montagematerial", "Installation material"),
	("3216", "Equipment", "Absturzsicherung", "Fall protection"),
	("3217", "Equipment", "Baustelleneinrichtung", "Site setup"),
	("3218", "Equipment", "Krane", "Cranes"),
	("3219", "Equipment", "Geräte", "Equipment"),
	("3220", "Subcontracting", "Netze + Gerüste", "Nets and scaffolding"),
	("3221", "Subcontracting", "Dachabdichtung", "Roof waterproofing"),
	("3222", "Subcontracting", "Dachentwässerung", "Roof drainage"),
	("3223", "Subcontracting", "Dachlichtsysteme", "Rooflight systems"),
	("3224", "Subcontracting", "Türen + Tore", "Doors and gates"),
	("3225", "Subcontracting", "Fenster + PR-Fassaden", "Windows and curtain walls"),
	("3226", "Material", "Lüfter + Lamellen", "Ventilators and louvres"),
	("3227", "Material", "Sonstige Einbauten", "Other installations"),
	("3228", "Subcontracting", "Stahlbau", "Structural steelwork"),
	("3229", "Subcontracting", "SF-Fremdleistung", "Subcontracted services (SF)"),
	("3230", "Subcontracting", "Entsorgung", "Disposal"),
	("3231", "Other", "Sonstiges", "Miscellaneous"),
]

# Numbers 01-30 used before the switch to the Moss accounts (Phase 2, first build).
LEGACY_NUMBERS = {f"{i:02d}": f"32{i:02d}" for i in range(1, 25)} | {
	"25": "3226", "26": "3227", "27": "3228", "28": "3229", "29": "3230", "30": "3231",
}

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
	"""Create or align the 31 groups, then fold the legacy numbers 01-30 into them. Idempotent."""
	for no, cost_type, title_de, title_en in COST_GROUPS:
		if not frappe.db.exists("Borgel Cost Group", no):
			frappe.get_doc(
				{"doctype": "Borgel Cost Group", "cost_group_no": no, "cost_type": cost_type,
				 "title_de": title_de, "title_en": title_en}
			).insert(ignore_permissions=True)
			continue
		doc = frappe.get_doc("Borgel Cost Group", no)
		if doc.title_de != title_de:
			# number was used for something else before (Phase 1 demo): its suppliers do not fit
			doc.set("default_suppliers", [])
		doc.update({"cost_type": cost_type, "title_de": title_de, "title_en": title_en, "disabled": 0})
		doc.save(ignore_permissions=True)
	migrate_legacy_numbers()


def migrate_legacy_numbers():
	"""Merge groups 01-30 into 3201-3231; links in calculations, items, RFQs etc. follow the rename."""
	for old, new in LEGACY_NUMBERS.items():
		if not frappe.db.exists("Borgel Cost Group", old):
			continue
		suppliers = [d.supplier for d in frappe.get_doc("Borgel Cost Group", old).default_suppliers]
		frappe.rename_doc("Borgel Cost Group", old, new, merge=True, force=True, show_alert=False)
		target = frappe.get_doc("Borgel Cost Group", new)
		known = {d.supplier for d in target.default_suppliers}
		for s in suppliers:
			if s not in known:
				target.append("default_suppliers", {"supplier": s})
		target.save(ignore_permissions=True)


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
