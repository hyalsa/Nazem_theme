"""Nazem brand values.

Names that the admin may change live in Nazem Settings; everything else
(logo, icons, which product names are replaced) is fixed here.
"""

import hashlib
import os
from functools import lru_cache

import frappe

SETTINGS = "Nazem Settings"
CACHE_KEY = "nazem_theme:brand"

LOGO_FILE = "nazem-logo.webp"

DEFAULTS = frappe._dict(
	enabled=1,
	brand_name="Nazem",
	brand_name_ar="ناظم",
	erp_label="ERP",
	erp_label_ar="الأعمال",
)

# app -> product name to replace, plain names, icon, URL prefix of its own interface.
# Apps carry plain names (ERP, HR, CRM ...); only the system itself is called Nazem.
APPS = {
	"frappe": {
		"source_name": "Frappe Framework",
		"brand_name": "Framework",
		"brand_name_ar": "إطار العمل",
		"icon": "nazem-frappe",
		"spa": [],
	},
	"erpnext": {
		"source_name": "ERPNext",
		"icon": "nazem-erpnext",
		"spa": [],
	},
	"hrms": {
		"source_name": "Frappe HR",
		"brand_name": "HR",
		"brand_name_ar": "موارد بشرية",
		"icon": "nazem-hrms",
		"spa": ["/hrms", "/hr"],
	},
	"crm": {
		"source_name": "Frappe CRM",
		"brand_name": "CRM",
		"brand_name_ar": "علاقات عملاء",
		"icon": "nazem-crm",
		"spa": ["/crm"],
	},
	"helpdesk": {
		"source_name": "Frappe Helpdesk",
		"brand_name": "Helpdesk",
		"brand_name_ar": "الدعم الفني",
		"icon": "nazem-helpdesk",
		"spa": ["/helpdesk"],
	},
	"insights": {
		"source_name": "Frappe Insights",
		"brand_name": "Insights",
		"brand_name_ar": "التحليلات",
		"icon": "nazem-insights",
		"spa": ["/insights"],
	},
	"lms": {
		"source_name": "Frappe LMS",
		"brand_name": "Learning",
		"brand_name_ar": "التعلم",
		"icon": "nazem-lms",
		"spa": ["/lms"],
	},
	"drive": {
		"source_name": "Frappe Drive",
		"brand_name": "Drive",
		"brand_name_ar": "الملفات",
		"icon": "nazem-drive",
		"spa": ["/drive"],
	},
}


@lru_cache(maxsize=256)
def _fingerprint(path: str, _mtime: int, _size: int) -> str:
	with open(path, "rb") as f:
		return hashlib.sha1(f.read()).hexdigest()[:8]


def asset_url(name: str, folder: str = "images") -> str:
	"""Address of one of our own files, ending in a fingerprint of its content.

	Servers tell browsers to keep files under /assets for a year. With the
	fingerprint, a changed picture has a new address, so everyone gets it at once.
	"""
	url = f"/assets/nazem_theme/{folder}/{name}"
	try:
		path = frappe.get_app_path("nazem_theme", "public", folder, name)
		stat = os.stat(path)
		return f"{url}?v={_fingerprint(path, stat.st_mtime_ns, stat.st_size)}"
	except OSError:
		return url


def icon_url(app: str, size: int | None = None) -> str:
	icon = APPS.get(app, {}).get("icon", "nazem-erpnext")
	return asset_url(f"{icon}-{size}.png" if size else f"{icon}.svg")


def logo_url() -> str:
	return asset_url(LOGO_FILE)


def get_brand() -> frappe._dict:
	"""Brand values: Nazem Settings over the defaults, cached.

	`brand.apps` holds every known app that is installed on this site, with its
	tile name (English/Arabic) and icon.
	"""

	def _load():
		brand = frappe._dict(DEFAULTS)
		if frappe.db.exists("DocType", SETTINGS):
			doc = frappe.get_single(SETTINGS)
			brand.enabled = int(doc.enabled or 0)
			for field in ("brand_name", "brand_name_ar", "erp_label", "erp_label_ar"):
				brand[field] = (doc.get(field) or "").strip() or DEFAULTS[field]

		installed = set(frappe.get_installed_apps())
		apps = {}
		for app, spec in APPS.items():
			if app not in installed:
				continue
			if app == "erpnext":
				names = (brand.brand_name, brand.brand_name_ar, brand.erp_label, brand.erp_label_ar)
			else:
				names = (spec["brand_name"], spec["brand_name_ar"], spec["brand_name"], spec["brand_name_ar"])
			apps[app] = {
				"source_name": spec["source_name"],
				"brand_name": names[0],
				"brand_name_ar": names[1],
				"label": names[2],
				"label_ar": names[3],
				"icon": icon_url(app),
				"spa": spec["spa"],
			}
		brand.apps = apps
		return brand

	return frappe._dict(frappe.cache.get_value(CACHE_KEY, generator=_load))


def clear_brand_cache():
	frappe.cache.delete_value(CACHE_KEY)


def is_arabic(lang: str | None) -> bool:
	return (lang or "").lower().startswith("ar")


def current_lang() -> str:
	return getattr(frappe.local, "lang", None) or "en"


def system_name(lang: str | None = None, brand=None) -> str:
	"""The system's name (ناظم / Nazem)."""
	brand = brand or get_brand()
	return brand.brand_name_ar if is_arabic(lang or current_lang()) else brand.brand_name


def tile_label(entry: dict, lang: str | None = None) -> str:
	"""Name under an app's icon (ERP, HR, CRM ...)."""
	return entry["label_ar"] if is_arabic(lang or current_lang()) else entry["label"]


def match_app(app_name: str | None, title: str | None, brand) -> dict | None:
	if app_name in brand.apps:
		return brand.apps[app_name]
	for entry in brand.apps.values():
		if title and title.strip() == entry["source_name"]:
			return entry
	return None
