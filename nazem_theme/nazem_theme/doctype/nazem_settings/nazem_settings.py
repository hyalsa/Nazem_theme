# Copyright (c) 2026, Hyal Establishment. All rights reserved.

import frappe
from frappe.model.document import Document


class NazemSettings(Document):
	def validate(self):
		# Second lock behind the has_permission hook: only the Administrator account saves.
		if frappe.session.user != "Administrator":
			frappe.throw(frappe._("Not permitted"), frappe.PermissionError)
		for field in ("brand_name", "brand_name_ar", "erp_label", "erp_label_ar", "alert_email"):
			self.set(field, (self.get(field) or "").strip())

	def on_update(self):
		from nazem_theme.install import on_settings_change

		on_settings_change(self)
