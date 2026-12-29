"""Put the brand on a site, and take it off.

Only official settings are written, and each one's previous value is kept so
that turning the brand off or uninstalling puts it back:

	Navbar Settings  > App Logo
	Website Settings > App Name, Favicon, Splash Image, Footer "Powered by"
	System Settings  > Application Name, Disable Standard Email Footer, welcome guides,
	                   product suggestions, "updated to a new version" popup and
	                   usage reports to the makers off
	FCRM Settings    > Brand Name, Brand Logo, Favicon       (when CRM is installed)
	HD Settings      > Brand Name, Brand Logo, Favicon       (when Helpdesk is installed)
	Translation      > "ERPNext", "Frappe HR" ... shown as the Nazem names
	Help / CRM menu  > "About" and every row that leads to the makers' sites hidden (traces.py)
	Site defaults    > the offer to install Insights above dashboards answered with "no"
	User             > welcome checklists of CRM and Helpdesk marked finished (onboarding.py)

A value someone changed by hand after Nazem set it is never overwritten
(except the logo, which is fixed) and is not "restored" on uninstall.
"""

import json
import os
import re

import frappe

from nazem_theme.brand import (
	DEFAULTS,
	SETTINGS,
	clear_brand_cache,
	get_brand,
	icon_url,
	is_arabic,
	logo_url,
	system_name,
	tile_label,
)
from nazem_theme.monitor import guard, missed
from nazem_theme.onboarding import finish_all, restore_all
from nazem_theme.traces import clean_sample_ticket, hide_rows, restore_sample_ticket, show_rows

DEFAULT = "Site Default"  # marks an entry of previous_settings kept among the site's defaults
FIXED = {("Navbar Settings", "app_logo"), ("Website Settings", "favicon"), ("Website Settings", "splash_image")}


# ------------------------------------------------------------------
# Hooks
# ------------------------------------------------------------------
@guard("after_install")
def after_install():
	ensure_settings()
	apply_brand()


@guard("after_migrate")
def after_migrate():
	# Every `bench migrate`: strings added by a newer Frappe / ERPNext get the names too.
	if not frappe.db.exists("DocType", SETTINGS):
		return missed("after_migrate", "Nazem Settings doctype not found")
	ensure_settings()
	apply_brand()


@guard("before_uninstall")
def before_uninstall():
	remove_brand()
	from nazem_theme.monitor import forget_state, idle

	forget_state()
	idle()  # nothing is recorded after the state file is removed


@guard("app_change")
def on_app_change(app=None, *args, **kwargs):
	"""Another app was installed or removed: its names, icons and settings follow at once."""
	from nazem_theme.monitor import idle

	if app == "nazem_theme" or not frappe.db.exists("DocType", SETTINGS):
		return idle()
	if "nazem_theme" not in frappe.get_installed_apps():
		return idle()
	apply_brand()


def on_settings_change(doc, method=None):
	"""Nazem Settings saved: apply or remove the brand."""
	apply_brand_guarded()


@guard("apply_brand")
def apply_brand_guarded():
	apply_brand()


@guard("language_change")
def on_language_change(doc, method=None):
	"""Someone switched to a language that has no Nazem names yet."""
	from nazem_theme.monitor import idle

	if frappe.flags.in_install or frappe.flags.in_migrate or frappe.flags.in_uninstall:
		return idle()
	lang = doc.get("language")
	if not lang or not doc.has_value_changed("language") or not get_brand().enabled:
		return idle()
	managed = _get_json("managed_translations", [])
	if managed and frappe.db.exists("Translation", {"language": lang, "name": ("in", managed)}):
		return idle()
	frappe.enqueue("nazem_theme.install.sync_translations_job", queue="short", enqueue_after_commit=True)


@guard("language_change")
def sync_translations_job():
	sync_translations()
	_clear_caches()


# ------------------------------------------------------------------
# Apply / remove
# ------------------------------------------------------------------
def ensure_settings():
	"""First install: fill the names with the defaults and turn the brand on."""
	first = frappe.db.get_single_value(SETTINGS, "brand_name") is None
	for field in ("brand_name", "brand_name_ar", "erp_label", "erp_label_ar"):
		if not frappe.db.get_single_value(SETTINGS, field):
			frappe.db.set_single_value(SETTINGS, field, DEFAULTS[field])
	if first:
		frappe.db.set_single_value(SETTINGS, "enabled", 1)
	clear_brand_cache()


def apply_brand():
	clear_brand_cache()
	brand = get_brand()
	if not brand.enabled:
		remove_brand()
		return

	lang = frappe.db.get_single_value("System Settings", "language") or "en"
	name = system_name(lang, brand)
	wanted = [
		("Navbar Settings", "app_logo", logo_url(), False),
		("Website Settings", "favicon", logo_url(), False),
		("Website Settings", "splash_image", logo_url(), False),
		("Website Settings", "app_name", name, False),
		("Website Settings", "footer_powered", name, False),
		("System Settings", "app_name", name, False),
		("System Settings", "disable_standard_email_footer", 1, True),
		("System Settings", "enable_onboarding", 0, True),
		("System Settings", "disable_product_suggestion", 1, True),
		("System Settings", "disable_change_log_notification", 1, True),
		("System Settings", "enable_telemetry", 0, True),
	]
	crm = brand.apps.get("crm")
	if crm:
		wanted += [
			("FCRM Settings", "brand_name", tile_label(crm, lang), False),
			("FCRM Settings", "brand_logo", icon_url("crm"), False),
			("FCRM Settings", "favicon", icon_url("crm", 180), False),
		]

	helpdesk = brand.apps.get("helpdesk")
	if helpdesk:
		wanted += [
			("HD Settings", "brand_name", tile_label(helpdesk, lang), False),
			("HD Settings", "brand_logo", icon_url("helpdesk"), False),
			("HD Settings", "favicon", icon_url("helpdesk", 180), False),
		]

	for doctype, field, value, also_default in wanted:
		_set_setting(doctype, field, value, also_default, force=(doctype, field) in FIXED)

	_set_default("skip_insights_dashboards_prompt", 9)  # the offer to install Insights above dashboards

	# Settings Nazem no longer manages (CRM uninstalled ...): put them back.
	backup = _get_json("previous_settings", {})
	keep = {f"{d}|{f}" for d, f, _v, _x in wanted} | {f"{DEFAULT}|skip_insights_dashboards_prompt"}
	for key in [k for k in backup if k not in keep]:
		_restore_setting(key, backup.pop(key))
	_set_json("previous_settings", backup)

	sync_translations(brand)
	finish_all(brand)
	_set_json("hidden_rows", hide_rows(_get_json("hidden_rows", [])))
	_set_json("previous_texts", clean_sample_ticket(_get_json("previous_texts", []), brand.brand_name))
	_forget_history()
	_clear_caches()


def _forget_history():
	"""No change history is kept for Nazem Settings: other System Managers could read it."""
	frappe.db.delete("Version", {"ref_doctype": SETTINGS})


def remove_brand():
	for key, entry in _get_json("previous_settings", {}).items():
		_restore_setting(key, entry)
	_set_json("previous_settings", {})

	for name in _get_json("managed_translations", []):
		if frappe.db.exists("Translation", name):
			frappe.delete_doc("Translation", name, ignore_permissions=True, force=True)
	_set_json("managed_translations", [])
	restore_all()
	show_rows(_get_json("hidden_rows", []))
	_set_json("hidden_rows", [])
	restore_sample_ticket(_get_json("previous_texts", []))
	_set_json("previous_texts", [])
	_forget_history()
	_clear_caches()


def _set_default(name, value):
	"""A choice Frappe keeps among its site defaults, not in a settings page."""
	backup = _get_json("previous_settings", {})
	key = f"{DEFAULT}|{name}"
	if key not in backup:
		backup[key] = {"previous": frappe.defaults.get_global_default(name), "ours": value}
		_set_json("previous_settings", backup)
		frappe.defaults.set_global_default(name, value)


def _restore_setting(key, entry):
	doctype, field = key.split("|", 1)
	if doctype == DEFAULT:
		if entry.get("previous") is None:
			frappe.defaults.clear_default(key=field, parent="__default")
		else:
			frappe.defaults.set_global_default(field, entry["previous"])
		return
	if not frappe.db.exists("DocType", doctype):
		return
	current = frappe.db.get_single_value(doctype, field)
	if str(current or "") == str(entry.get("ours") or ""):
		frappe.db.set_single_value(doctype, field, entry.get("previous"))
		if entry.get("default"):
			frappe.db.set_default(field, entry.get("previous"))


def _set_setting(doctype, field, value, also_default=False, force=False):
	if not frappe.db.exists("DocType", doctype) or not frappe.get_meta(doctype).has_field(field):
		missed(None, f"setting {doctype} > {field} not found")
		return
	backup = _get_json("previous_settings", {})
	key = f"{doctype}|{field}"
	current = frappe.db.get_single_value(doctype, field)
	entry = backup.get(key)

	if entry and str(current or "") != str(entry.get("ours") or ""):
		if not force:
			return  # changed by hand after Nazem set it: theirs stays
		entry["previous"] = current
	if not entry:
		entry = backup[key] = {"previous": current, "default": also_default}
	entry["ours"] = value
	_set_json("previous_settings", backup)

	if str(current or "") != str(value):
		frappe.db.set_single_value(doctype, field, value)
	if also_default:
		frappe.db.set_default(field, value)


def _get_json(field, default):
	if not frappe.db.exists("DocType", SETTINGS):
		return default
	raw = frappe.db.get_single_value(SETTINGS, field)
	try:
		return json.loads(raw) if raw else default
	except ValueError:
		return default


def _set_json(field, value):
	if frappe.db.exists("DocType", SETTINGS):
		frappe.db.set_single_value(SETTINGS, field, json.dumps(value, ensure_ascii=False))


# ------------------------------------------------------------------
# Translations: product names -> Nazem names, in every language in use
# ------------------------------------------------------------------
DB_LABELS = {
	"Module Onboarding": ["title", "subtitle", "success_message"],
	"Onboarding Step": ["title", "description"],
	"Workspace": ["title", "label"],
	"Workspace Sidebar": ["title"],
}


def _languages():
	langs = {"en", "ar", frappe.db.get_single_value("System Settings", "language") or "en"}
	langs.update(l for l in frappe.get_all("User", pluck="language", distinct=True) if l)
	return sorted(l for l in langs if frappe.db.exists("Language", l))


# Sentences that keep the maker's name: its copyright line, and steps that tell someone to
# look for "Frappe" on another company's website (the search would fail under another name).
KEEP_NAME = re.compile(r"Frappe Technologies|search for Frappe|Add Frappe as an app")


def _replacements(brand):
	"""(source, english, arabic), longest source first."""
	pairs = [(e["source_name"], e["brand_name"], e["brand_name_ar"]) for e in brand.apps.values()]
	pairs += [("Frappe Mail", "Mail API", "خدمة البريد"), ("Frappe", brand.brand_name, brand.brand_name_ar)]
	return sorted(pairs, key=lambda p: len(p[0]), reverse=True)


def _source_messages(sources):
	from babel.messages.pofile import read_po

	found = set()
	for app in frappe.get_installed_apps():
		if app == "nazem_theme":
			continue
		pot = frappe.get_app_path(app, "locale", "main.pot")
		if not os.path.exists(pot):
			continue
		with open(pot, "rb") as f:
			for message in read_po(f):
				msgid = message.id[0] if isinstance(message.id, tuple | list) else message.id
				if msgid and any(s in msgid for s in sources) and not KEEP_NAME.search(msgid):
					found.add((msgid, message.context or ""))
	for doctype, fields in DB_LABELS.items():
		if not frappe.db.exists("DocType", doctype):
			continue
		meta = {df.fieldname for df in frappe.get_meta(doctype).fields}
		for field in (f for f in fields if f in meta):
			for value in frappe.get_all(doctype, pluck=field, distinct=True):
				if value and any(s in value for s in sources):
					found.add((value, ""))
	found.update((s, "") for s in sources)
	return found


def _rebrand(text, replacements, arabic):
	tokens = {}
	for i, (source, english, arabic_name) in enumerate(replacements):
		if source in text:
			token = f"\x00{i}\x00"
			text = text.replace(source, token)
			tokens[token] = arabic_name if arabic else english
	for token, value in tokens.items():
		text = text.replace(token, value)
	return text


def sync_translations(brand=None):
	from frappe.translate import get_translations_from_apps

	brand = brand or get_brand()
	replacements = _replacements(brand)
	sources = [s for s, _e, _a in replacements]
	messages = _source_messages(sources) if sources else set()
	# CRM shows its plain name through the translations: it must read as under the icon.
	labels = {e["brand_name"]: e["brand_name_ar"] for app, e in brand.apps.items() if app in ("crm", "helpdesk")}
	if sources and len(messages) <= len(sources):
		missed(None, "no product strings found in the apps' translation catalogs")

	managed = set(_get_json("managed_translations", []))
	keep = set()
	for lang in _languages():
		arabic = is_arabic(lang)
		catalog = get_translations_from_apps(lang)
		if arabic:
			for label, name_ar in labels.items():
				if name := _upsert_translation(lang, label, "", name_ar, managed):
					keep.add(name)
		for msgid, context in messages:
			translated = catalog.get(f"{msgid}:{context}" if context else msgid) or catalog.get(msgid)
			if msgid in sources:
				text = _rebrand(msgid, replacements, arabic)
			elif translated:
				text = _rebrand(translated, replacements, arabic)
			else:
				text = _rebrand(msgid, replacements, False)  # untranslated sentence stays English
			if text == (translated or msgid):
				continue
			name = _upsert_translation(lang, msgid, context, text, managed)
			if name:
				keep.add(name)

	for name in managed - keep:
		if frappe.db.exists("Translation", name):
			frappe.delete_doc("Translation", name, ignore_permissions=True, force=True)
	_set_json("managed_translations", sorted(keep))


def _upsert_translation(lang, source_text, context, text, managed):
	rows = frappe.get_all(
		"Translation",
		filters={"language": lang, "source_text": source_text},
		fields=["name", "translated_text", "context"],
	)
	existing = next((r for r in rows if (r.context or "") == (context or "")), None)
	if existing:
		if existing.name not in managed:
			return None  # a translation someone made by hand: left alone
		if existing.translated_text != text:
			frappe.db.set_value("Translation", existing.name, "translated_text", text)
		return existing.name
	doc = frappe.get_doc(
		{
			"doctype": "Translation",
			"language": lang,
			"source_text": source_text,
			"context": context or None,
			"translated_text": text,
		}
	)
	doc.insert(ignore_permissions=True)
	return doc.name


def _clear_caches():
	from frappe.translate import clear_cache as clear_translation_cache

	clear_brand_cache()
	clear_translation_cache()
	frappe.clear_cache()
