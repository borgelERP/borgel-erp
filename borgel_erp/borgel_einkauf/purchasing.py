"""Purchasing flow on top of ERPNext standard:

customer order (Sales Order) -> requests for quotation per cost group -> supplier quotations
-> price comparison -> award -> Purchase Order.

Only the hand-over from the customer order and the award are added here. Everything else
(RFQ, Supplier Quotation, Purchase Order, numbering, permissions, print) stays ERPNext standard.
"""

import json
from collections import OrderedDict

import frappe
from frappe import _
from frappe.utils import add_days, cstr, flt, getdate, nowdate

NO_COST_GROUP = "__none__"
DEFAULT_LEAD_DAYS = 14


@frappe.whitelist()
def get_items_for_rfq(sales_order: str) -> list[dict]:
	"""Items of a submitted customer order, with cost group and already-requested flag, for the selection dialog."""
	so = _get_submitted_sales_order(sales_order)
	requested = set(
		frappe.get_all(
			"Request for Quotation Item",
			filters={"borgel_sales_order": so.name, "docstatus": ["<", 2]},
			pluck="borgel_sales_order_item",
		)
	)
	return [
		{
			"name": row.name,
			"oz": row.get("borgel_oz"),
			"item_code": row.item_code,
			"item_name": row.item_name,
			"qty": row.qty,
			"uom": row.uom,
			"cost_group": row.get("borgel_cost_group"),
			"already_requested": row.name in requested,
		}
		for row in so.items
	]


@frappe.whitelist()
def make_rfqs_from_sales_order(
	sales_order: str,
	items: str | list | None = None,
	group_by_cost_group: int | str = 1,
	suppliers: str | list | None = None,
) -> list[str]:
	"""Create draft Requests for Quotation from selected customer order items.

	- items: names of Sales Order Item rows; all rows when empty.
	- group_by_cost_group: one RFQ per cost group, so each trade only receives its own positions.
	- suppliers: explicit supplier list; otherwise the default suppliers of each cost group.
	"""
	frappe.has_permission("Request for Quotation", "create", throw=True)
	so = _get_submitted_sales_order(sales_order)
	item_names = _as_list(items)
	explicit_suppliers = _as_list(suppliers)

	rows = [row for row in so.items if not item_names or row.name in item_names]
	unknown = set(item_names) - {row.name for row in so.items}
	if unknown:
		frappe.throw(_("Items {0} do not belong to customer order {1}.").format(", ".join(sorted(unknown)), so.name))
	if not rows:
		frappe.throw(_("Select at least one item."))

	groups: OrderedDict[str, list] = OrderedDict()
	for row in sorted(rows, key=lambda r: (cstr(r.get("borgel_cost_group")), cstr(r.get("borgel_oz")), r.idx)):
		key = (row.get("borgel_cost_group") or NO_COST_GROUP) if int(group_by_cost_group) else NO_COST_GROUP
		groups.setdefault(key, []).append(row)

	missing = []
	plans = []
	for cost_group, group_rows in groups.items():
		group_suppliers = explicit_suppliers or _default_suppliers(cost_group)
		if not group_suppliers:
			missing.append(cost_group)
			continue
		plans.append((cost_group, group_rows, group_suppliers))

	if missing:
		labels = [_("without cost group") if cg == NO_COST_GROUP else cg for cg in missing]
		frappe.throw(
			_("No suppliers for: {0}. Add default suppliers to the cost group or choose suppliers explicitly.").format(
				", ".join(labels)
			),
			title=_("Suppliers missing"),
		)

	return [_create_rfq(so, cost_group, group_rows, group_suppliers).name for cost_group, group_rows, group_suppliers in plans]


@frappe.whitelist()
def get_price_comparison(request_for_quotation: str) -> dict:
	"""Rates of all non-cancelled supplier quotations for an RFQ, per RFQ item, with the cheapest supplier per item."""
	frappe.has_permission("Request for Quotation", "read", request_for_quotation, throw=True)
	rfq = frappe.get_doc("Request for Quotation", request_for_quotation)

	quotes = frappe.db.sql(
		"""
		select sq.name as supplier_quotation, sq.supplier, sq.docstatus, sq.currency,
			sqi.request_for_quotation_item as rfq_item, sqi.rate, sqi.amount, sqi.qty
		from `tabSupplier Quotation Item` sqi
		join `tabSupplier Quotation` sq on sq.name = sqi.parent
		where sqi.request_for_quotation = %s and sq.docstatus < 2
		order by sq.supplier, sq.creation
		""",
		rfq.name,
		as_dict=True,
	)

	# latest quotation per supplier wins
	latest: dict[str, str] = {}
	for q in quotes:
		latest[q.supplier] = q.supplier_quotation
	quotes = [q for q in quotes if latest[q.supplier] == q.supplier_quotation]

	suppliers = list(OrderedDict.fromkeys(q.supplier for q in quotes))
	by_item: dict[str, dict] = {}
	for q in quotes:
		by_item.setdefault(q.rfq_item, {})[q.supplier] = q

	rows = []
	totals = {s: 0.0 for s in suppliers}
	complete = {s: True for s in suppliers}
	for item in rfq.items:
		offers = by_item.get(item.name, {})
		rates = {s: flt(o.rate) for s, o in offers.items() if flt(o.rate) > 0}
		best = min(rates, key=rates.get) if rates else None
		for s in suppliers:
			if s in rates:
				totals[s] += rates[s] * flt(item.qty)
			else:
				complete[s] = False
		rows.append(
			{
				"rfq_item": item.name,
				"oz": item.get("borgel_oz"),
				"item_code": item.item_code,
				"item_name": item.item_name,
				"qty": item.qty,
				"uom": item.uom,
				"rates": rates,
				"best_supplier": best,
			}
		)

	ranked = sorted((s for s in suppliers if complete[s]), key=lambda s: totals[s])
	return {
		"request_for_quotation": rfq.name,
		"suppliers": suppliers,
		"supplier_quotations": {s: latest[s] for s in suppliers},
		"submitted": {q.supplier: q.docstatus == 1 for q in quotes},
		"rows": rows,
		"totals": totals,
		"complete": complete,
		"best_total_supplier": ranked[0] if ranked else None,
	}


@frappe.whitelist()
def award_supplier_quotation(supplier_quotation: str) -> str:
	"""Award a submitted supplier quotation: create a draft Purchase Order from it (ERPNext standard mapping)."""
	from erpnext.buying.doctype.supplier_quotation.supplier_quotation import make_purchase_order

	frappe.has_permission("Purchase Order", "create", throw=True)
	sq = frappe.get_doc("Supplier Quotation", supplier_quotation)
	if sq.docstatus != 1:
		frappe.throw(_("Submit supplier quotation {0} before awarding it.").format(sq.name))

	existing = frappe.db.get_value(
		"Purchase Order Item", {"supplier_quotation": sq.name, "docstatus": ["<", 2]}, "parent"
	)
	if existing:
		frappe.throw(_("Supplier quotation {0} is already awarded in purchase order {1}.").format(sq.name, existing))

	po = make_purchase_order(sq.name)
	for row in po.items:
		if not row.schedule_date:
			row.schedule_date = add_days(nowdate(), DEFAULT_LEAD_DAYS)
	po.insert()
	return po.name


def _create_rfq(so, cost_group: str, rows: list, suppliers: list[str]):
	company = so.company
	schedule_date = _schedule_date(so)
	cg = None if cost_group == NO_COST_GROUP else frappe.get_cached_doc("Borgel Cost Group", cost_group)

	rfq = frappe.new_doc("Request for Quotation")
	rfq.company = company
	rfq.transaction_date = nowdate()
	rfq.schedule_date = schedule_date
	rfq.borgel_sales_order = so.name
	rfq.borgel_cost_group = cg.name if cg else None
	rfq.subject = _rfq_subject(so, cg)
	rfq.message_for_supplier = _("Please send us your quotation for the items listed.")
	for supplier in suppliers:
		rfq.append("suppliers", {"supplier": supplier})
	for row in rows:
		rfq.append(
			"items",
			{
				"item_code": row.item_code,
				"item_name": row.item_name,
				"description": row.description,
				"qty": row.qty,
				"uom": row.uom,
				"stock_uom": row.stock_uom,
				"conversion_factor": row.conversion_factor or 1,
				"schedule_date": schedule_date,
				"warehouse": row.warehouse,
				"project_name": row.get("project") or so.get("project"),
				"borgel_oz": row.get("borgel_oz"),
				"borgel_cost_group": row.get("borgel_cost_group"),
				"borgel_show_long_text": row.get("borgel_show_long_text"),
				"borgel_sales_order": so.name,
				"borgel_sales_order_item": row.name,
			},
		)
	rfq.insert()
	return rfq


def _rfq_subject(so, cg) -> str:
	# Subject is sent to the supplier, so it uses neutral data only (order, customer, cost group no.).
	parts = [so.name, so.customer_name or so.customer]
	if cg:
		parts.append(f"{cg.cost_group_no} {cg.title_de}")
	return " / ".join(p for p in parts if p)[:140]


def _schedule_date(so):
	candidates = [getdate(so.delivery_date)] if so.get("delivery_date") else []
	fallback = getdate(add_days(nowdate(), DEFAULT_LEAD_DAYS))
	return max(candidates + [fallback]) if candidates else fallback


def _default_suppliers(cost_group: str) -> list[str]:
	if cost_group == NO_COST_GROUP:
		return []
	return [d.supplier for d in frappe.get_cached_doc("Borgel Cost Group", cost_group).default_suppliers]


def _get_submitted_sales_order(name: str):
	frappe.has_permission("Sales Order", "read", name, throw=True)
	so = frappe.get_doc("Sales Order", name)
	if so.docstatus != 1:
		frappe.throw(_("Customer order {0} must be submitted first.").format(so.name))
	return so


def _as_list(value) -> list[str]:
	if not value:
		return []
	if isinstance(value, str):
		value = json.loads(value) if value.strip().startswith("[") else [value]
	return [cstr(v) for v in value if v]
