"""What runs while people use the system: names and icons on the way to the browser.

Nothing here is saved; each function adjusts data that Frappe is about to send.
Every function runs inside `guard`, so a failure leaves Frappe's original
output untouched.
"""

import re

import frappe

from nazem_theme.brand import asset_url, get_brand, icon_url, logo_url, match_app, tile_label
from nazem_theme.monitor import guard, idle, missed

DESK_CSS = "nazem.bundle.css"
SPA_CSS = "nazem_spa.bundle.css"
LINKS_CSS = "nazem_links.bundle.css"
# Extra stylesheet for one app's page only.
SPA_APP_CSS = {"hrms": "nazem_hrms.bundle.css", "crm": "nazem_crm.bundle.css", "helpdesk": "nazem_helpdesk.bundle.css"}


def built_css(name: str) -> str | None:
	"""URL of a built stylesheet (its file name changes with every build), or None if not built."""
	from frappe.utils import get_assets_json

	return get_assets_json().get(name)


# ------------------------------------------------------------------
# Desk boot: apps screen, sidebar app switcher, "Desktop Icons" layout
# ------------------------------------------------------------------
@guard("boot_session")
def boot_session(bootinfo):
	brand = get_brand()
	if not brand.enabled:
		return idle()

	if not built_css(DESK_CSS):
		missed("boot_session", "theme stylesheet is not built: run bench build --app nazem_theme")

	lang = bootinfo.get("lang")
	renamed = set()
	for app in bootinfo.get("app_data") or []:
		entry = match_app(app.get("app_name"), app.get("app_title"), brand)
		if entry:
			app["app_title"] = tile_label(entry, lang)
			app["app_logo_url"] = entry["icon"]
			renamed.add(app.get("app_name"))

	if "erpnext" in brand.apps and "erpnext" not in renamed and bootinfo.get("app_data") is not None:
		missed("boot_session", "ERPNext tile not found in boot app_data")

	_desktop_icons(bootinfo, brand)

	# The bare product name labels the ERP's tile and folder: show the tile name there.
	messages = bootinfo.get("__messages")
	erp = brand.apps.get("erpnext")
	if erp and isinstance(messages, dict):
		messages[erp["source_name"]] = tile_label(erp, lang)


def _desktop_icons(bootinfo, brand):
	"""App folders of the "Desktop Icons" layout take our icon.

	A folder draws the app's own bundled icon when `desktop_icon_urls` lists one,
	otherwise `logo_url`, so that entry is dropped and `logo_url` set.
	"""
	urls = bootinfo.get("desktop_icon_urls") or {}
	for icon in bootinfo.get("desktop_icons") or []:
		if icon.get("icon_type") != "App":
			continue
		entry = brand.apps.get(icon.get("app"))
		if not entry:
			continue
		icon["logo_url"] = entry["icon"]
		own = f"/{frappe.scrub(icon.get('label') or '')}.svg"
		for variant, paths in (urls.get(icon.get("app")) or {}).items():
			if isinstance(paths, list):
				urls[icon["app"]][variant] = [p for p in paths if not p.endswith(own)]


# ------------------------------------------------------------------
# Apps screen (/apps). Same endpoint as Frappe's, same data, renamed.
# ------------------------------------------------------------------
def _core_apps(*args, **kwargs):
	from frappe.apps import get_apps as core_get_apps

	return core_get_apps()


@frappe.whitelist()
@guard("get_apps", fallback=_core_apps)
def get_apps():
	apps = _core_apps()
	brand = get_brand()
	if not brand.enabled:
		idle()
		return apps
	for app in apps:
		entry = match_app(app.get("name"), app.get("title"), brand)
		if entry:
			app["title"] = tile_label(entry)
			app["logo"] = entry["icon"]
	return apps


# ------------------------------------------------------------------
# Website pages and login: favicon and splash
# ------------------------------------------------------------------
@guard("update_website_context")
def update_website_context(context):
	if not get_brand().enabled:
		return idle()
	context["favicon"] = logo_url()
	context["splash_image"] = logo_url()


# ------------------------------------------------------------------
# Separate interfaces (Frappe HR at /hrms, CRM at /crm, Helpdesk ...)
#
# Their page is a fixed HTML file inside each app. On its way out the tab
# title, home-screen name and icons are replaced and the Nazem stylesheet is
# linked. Their scripts and body are not touched.
# ------------------------------------------------------------------
_TITLE = re.compile(r"<title>.*?</title>", re.S | re.I)
_APPLE_TITLE = re.compile(r'(<meta\s+name="apple-mobile-web-app-title"\s+content=")[^"]*(")', re.I)
_ICON = re.compile(r'(<link\b[^>]*\brel="(?:icon|shortcut icon)"[^>]*\bhref=")[^"]*(")', re.I)
_MANIFEST = re.compile(r'(<link\b[^>]*\brel="manifest"[^>]*\bhref=")[^"]*(")', re.I)
_MANIFEST_APPS = ("crm", "helpdesk", "hrms")
# Start-up pictures of the home-screen app show the maker's logo; without them the start is plain white.
_STARTUP = re.compile(r'\s*<link\b[^>]*\brel="apple-touch-startup-image"[^>]*>', re.I)
# The maker's signature in the page source.
_SIGNATURE = re.compile(r'<!-- Built on Frappe\.[^>]*-->\n?|[ \t]*<meta name="generator" content="frappe">\n?')
_APPLE_ICON = re.compile(r'(<link\b[^>]*\brel="(?:apple-touch-icon|mask-icon)"[^>]*\bhref=")[^"]*(")', re.I)


# An interface can also be the site's home page ("/"): its page is known by its own script.
_SPA_SCRIPT = re.compile(r'<script\b[^>]*\bsrc="/assets/(crm/frontend|helpdesk/desk|hrms/frontend|hrms/roster)/')


def _spa_for(path: str, brand, html: str = ""):
	if found := _SPA_SCRIPT.search(html):
		app = found.group(1).split("/")[0]
		if app in brand.apps:
			return app, brand.apps[app]
	for app, entry in brand.apps.items():
		for prefix in entry["spa"]:
			if path == prefix or path.startswith(prefix + "/"):
				return app, entry
	return None, None


@guard("after_request")
def after_request(response, request):
	if request.method != "GET" or response.status_code not in (200, 403, 404):
		return idle()
	if not (response.mimetype or "").startswith("text/html") or response.direct_passthrough:
		return idle()
	brand = get_brand()
	if not brand.enabled:
		return idle()

	html = response.get_data(as_text=True)
	if "</head>" not in html:
		return idle()  # a fragment, not a page
	app, entry = _spa_for(request.path or "", brand, html)
	if entry and response.status_code == 200:
		new = _spa_page(html, app, entry)
	else:
		new = _pictures(_SIGNATURE.sub("", html))
	if new is not None and new != html:
		response.set_data(new)


def _pictures(html: str) -> str:
	"""Addresses of our pictures for the stylesheets, with their fingerprints (see `asset_url`)."""
	names = {"logo": logo_url(), "desk": icon_url("frappe"), "erpnext": icon_url("erpnext")}
	names.update({app: icon_url(app) for app in SPA_APP_CSS})
	rules = "".join(f'--nazem-pic-{name}:url("{url}");' for name, url in names.items())
	return html.replace("</head>", f"<style>:root{{{rules}}}</style>\n</head>", 1)


def _spa_page(html: str, app: str, entry: dict) -> str | None:
	if "nazem_spa.bundle" in html:
		return None
	if not _TITLE.search(html):
		missed("after_request", f"{app}: page shell has no <title> to rebrand")
		return None

	label = frappe.utils.escape_html(tile_label(entry))
	icon = icon_url(app, 180)
	# Functions as replacements: the text is inserted as it is, never read as a pattern.
	html = _SIGNATURE.sub("", html)
	html = _TITLE.sub(lambda m: f"<title>{label}</title>", html, count=1)
	html = _APPLE_TITLE.sub(lambda m: m.group(1) + label + m.group(2), html)
	html = _ICON.sub(lambda m: m.group(1) + icon + m.group(2), html)
	# iPhone and iPad paint clear areas black: the home-screen icon has a white ground.
	html = _APPLE_ICON.sub(lambda m: m.group(1) + icon_url(app, 512) + m.group(2), html)
	html = _STARTUP.sub("", html)
	if app in _MANIFEST_APPS:
		html = _MANIFEST.sub(lambda m: m.group(1) + asset_url(f"{app}.json", "manifest") + m.group(2), html)

	links = ""
	for name in (SPA_CSS, LINKS_CSS, SPA_APP_CSS.get(app)):
		url = built_css(name) if name else None
		if url:
			links += f'<link rel="stylesheet" href="{frappe.utils.escape_html(url)}">\n'
		elif name:
			missed("after_request", f"{name} is not built: run bench build --app nazem_theme")
	return _pictures(html.replace("</head>", links + "</head>", 1))
