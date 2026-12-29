"""Places where Frappe talks about itself or sends people to its sites.

	- Rows of the Help menu (desk) and of the CRM menu ("About", support, forum, school,
	  manual): switched off with their own official "Hidden" box. Nothing is deleted.
	- The manual's address behind the "Documentation" buttons and help icons of lists,
	  forms and fields: left out of the answer the server sends, so Frappe itself does
	  not draw the button. The record in the database keeps it.
	- The same two rows in the menu of the apps screen are written inside Frappe's page
	  script, so they are left out of that script while the server sends it.
	- The sample ticket Helpdesk creates about itself: its text carries plain names.

Whatever is changed in the database is listed in Nazem Settings and put back when the
brand is turned off or uninstalled. A row someone shows again by hand stays shown.
"""

import json
import re

import frappe

from nazem_theme.monitor import guard, idle, missed

# The makers' own sites.
MAKER = (
	r"(?:https?:)?//(?:[\w-]+\.)*(?:frappe\.(?:io|cloud|school|tech)|frappecloud\.com|frappeframework\.com|"
	r"frappemail\.com|erpnext\.(?:com|org))(?![\w.-])|//github\.com/frappe(?![\w-])|//t\.me/frappe"
)
_MAKER = re.compile(MAKER, re.I)


def _is_about(row) -> bool:
	return "show_about" in (row.action or "") or row.item_label in ("About", "Frappe Support")


# parent doctype -> child doctype, its fields, which rows to switch off
ROWS = {
	"Navbar Settings": (
		"Navbar Item",
		("item_label", "action", "route"),
		lambda row: _is_about(row) or bool(_MAKER.search(row.route or "")),
	),
	"FCRM Settings": (
		"CRM Dropdown Item",
		("name1", "route"),
		lambda row: row.name1 == "about" or bool(_MAKER.search(row.route or "")),
	),
}


# ------------------------------------------------------------------
# Menu rows with an official "Hidden" box
# ------------------------------------------------------------------
def hide_rows(ours: list) -> list:
	"""Switch the rows off; returns the list of rows switched off by Nazem."""
	known = {tuple(row) for row in ours}
	for parent, (child, fields, is_maker) in ROWS.items():
		if not frappe.db.exists("DocType", parent) or not frappe.db.exists("DocType", child):
			continue
		rows = frappe.get_all(child, filters={"parenttype": parent}, fields=["name", "hidden", *fields])
		rows = [row for row in rows if is_maker(row)]
		if not rows:
			missed(None, f"{parent}: menu row About not found")
		for row in rows:
			if row.hidden or (child, row.name) in known:
				continue  # hidden already, or shown again by someone after us
			frappe.db.set_value(child, row.name, "hidden", 1, update_modified=False)
			known.add((child, row.name))
		frappe.clear_document_cache(parent, parent)
	return sorted([list(row) for row in known if frappe.db.exists(row[0], row[1])])


def show_rows(ours: list):
	allowed = {child for child, _fields, _is_maker in ROWS.values()}
	for child, name in ours:
		if child in allowed and frappe.db.exists("DocType", child) and frappe.db.exists(child, name):
			frappe.db.set_value(child, name, "hidden", 0, update_modified=False)
	for parent in ROWS:
		frappe.clear_document_cache(parent, parent)


# ------------------------------------------------------------------
# Menu of the apps screen: rows written inside Frappe's own page script
# ------------------------------------------------------------------
_MENU_ROW = re.compile(
	r'\{\s*icon: "[\w-]+",\s*label: "(?:About|Frappe Support)",\s*'
	r"onclick: function \(\) \{[^{}]*\},\s*order: \d+,?\s*\},"
)


def without_own_rows(script: str) -> tuple[str, int]:
	return _MENU_ROW.subn("", script)


def _apps_screen(text: str) -> str:
	"""Same answer Frappe gives for the apps screen, minus the two rows."""
	data = json.loads(text)
	removed = 0
	for doc in data.get("docs") or []:
		if doc.get("doctype") == "Page" and doc.get("name") == "desktop" and doc.get("script"):
			doc["script"], removed = without_own_rows(doc["script"])
	if removed != 2:
		missed("maker_links", f"apps screen menu: expected 2 rows to leave out, found {removed}")
	return json.dumps(data) if removed else text


# "documentation" (lists, forms) and "documentation_url" (fields, reports) in what the desk loads.
_MANUAL = re.compile(r'"(documentation(?:_url)?)":\s*"((?:[^"\\]|\\.)*)"')


def without_manual(text: str) -> str:
	return _MANUAL.sub(lambda m: f'"{m.group(1)}":""' if _MAKER.search(m.group(2)) else m.group(0), text)


@guard("maker_links")
def after_request(response, request):
	from nazem_theme.brand import get_brand

	path = (request.path or "").rstrip("/").rsplit("/", 1)[-1]
	if path == "frappe.desk.desk_page.getpage":
		change = _apps_screen if frappe.form_dict.get("name") == "desktop" else None
	elif path == "frappe.desk.form.load.getdoctype":
		change = without_manual
	elif path == "frappe.desk.form.load.getdoc":
		change = without_manual if frappe.form_dict.get("doctype") == "Report" else None
	else:
		change = None
	if not change or response.status_code != 200 or response.direct_passthrough or not get_brand().enabled:
		return idle()
	text = response.get_data(as_text=True)
	new = change(text)
	if new != text:
		response.set_data(new)


# ------------------------------------------------------------------
# Helpdesk's sample ticket ("Welcome to Helpdesk", from john@example.com)
# ------------------------------------------------------------------
_SAMPLE_TEXT = (
	(re.compile(r"\s*<li>\s*Check out our documentation at.*?</li>", re.S), ""),
	(re.compile(r"(?:<br\s*/?>\s*){0,2}If you need help, reach out to us here:.*?</a>", re.S), ""),
)


def _plain_sample(text: str, system: str) -> str:
	for pattern, new in _SAMPLE_TEXT:
		text = pattern.sub(new, text)
	return text.replace("Frappe Helpdesk", "Helpdesk").replace("Team Frappe", system)


def clean_sample_ticket(ours: list, system: str) -> list:
	"""Returns [doctype, name, field, original text] for every text changed so far."""
	known = {(d, n, f) for d, n, f, _text in ours}
	if not frappe.db.exists("DocType", "HD Ticket"):
		return ours
	tickets = frappe.get_all(
		"HD Ticket", filters={"subject": "Welcome to Helpdesk", "raised_by": "john@example.com"}, pluck="name"
	)
	texts = [("HD Ticket", t, "description") for t in tickets]
	for t in tickets:
		for name in frappe.get_all(
			"Communication", filters={"reference_doctype": "HD Ticket", "reference_name": str(t)}, pluck="name"
		):
			texts.append(("Communication", name, "content"))
	for doctype, name, field in texts:
		if (doctype, str(name), field) in known:
			continue
		text = frappe.db.get_value(doctype, name, field) or ""
		plain = _plain_sample(text, system) if "Frappe" in text else text
		if plain != text:
			frappe.db.set_value(doctype, name, field, plain, update_modified=False)
			ours = [*ours, [doctype, str(name), field, text]]
	return ours


def restore_sample_ticket(ours: list):
	allowed = {("HD Ticket", "description"), ("Communication", "content")}
	for doctype, name, field, text in ours:
		if (doctype, field) in allowed and frappe.db.exists("DocType", doctype) and frappe.db.exists(doctype, name):
			frappe.db.set_value(doctype, name, field, text, update_modified=False)
