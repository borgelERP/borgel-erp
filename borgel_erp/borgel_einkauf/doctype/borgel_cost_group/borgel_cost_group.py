# Copyright (c) 2026, Borgel and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class BorgelCostGroup(Document):
	def validate(self):
		self.cost_group_no = (self.cost_group_no or "").strip()
		suppliers = [d.supplier for d in self.default_suppliers]
		duplicates = {s for s in suppliers if suppliers.count(s) > 1}
		if duplicates:
			frappe.throw(_("Supplier {0} is listed more than once.").format(", ".join(sorted(duplicates))))

	def get_title(self, lang: str | None = None) -> str:
		"""Title in the requested language; falls back to German."""
		lang = (lang or frappe.local.lang or "de").split("-")[0]
		if lang == "en" and self.title_en:
			return self.title_en
		return self.title_de
