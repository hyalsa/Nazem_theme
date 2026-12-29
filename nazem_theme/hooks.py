app_name = "nazem_theme"
app_title = "Nazem Theme"
app_publisher = "Hyal Establishment"
app_description = "Nazem branding and theme for Frappe and ERPNext. Proprietary."
app_email = "admin@hyal.sa"
app_license = "Proprietary"

# This app changes only how the system looks and what it is called.
# No JavaScript of its own, no new endpoint, no core file edited.

# ------------------------------------------------------------------
# Theme: the same stylesheets for desk, login and website pages
# ------------------------------------------------------------------
# Built files: their name changes with every build, so browsers never show old colours.
app_include_css = ["nazem.bundle.css", "nazem_links.bundle.css"]
web_include_css = ["nazem.bundle.css", "nazem_links.bundle.css"]

# ------------------------------------------------------------------
# Names and icons, adjusted on the server before anything reaches the browser
# ------------------------------------------------------------------
boot_session = "nazem_theme.runtime.boot_session"
update_website_context = ["nazem_theme.runtime.update_website_context"]
after_request = ["nazem_theme.runtime.after_request", "nazem_theme.traces.after_request"]

# Same endpoint the apps screen already calls; the answer comes back renamed.
override_whitelisted_methods = {
	"frappe.apps.get_apps": "nazem_theme.runtime.get_apps",
}

# A language used for the first time gets its Nazem names; a new account does not
# meet the welcome checklists of CRM and Helpdesk.
doc_events = {
	"User": {
		"before_insert": "nazem_theme.onboarding.on_new_user",
		"on_update": "nazem_theme.install.on_language_change",
	},
	"System Settings": {"on_update": "nazem_theme.install.on_language_change"},
}

# Nazem Settings: the Administrator account only, even for other System Managers.
has_permission = {
	"Nazem Settings": "nazem_theme.monitor.only_administrator",
}

# Alert emails leave from the scheduler, never from a page request.
scheduler_events = {
	"all": ["nazem_theme.monitor.send_alerts"],
}

# ------------------------------------------------------------------
# Install / update / uninstall
# ------------------------------------------------------------------
after_install = "nazem_theme.install.after_install"
after_migrate = "nazem_theme.install.after_migrate"
before_uninstall = "nazem_theme.install.before_uninstall"

# Another app installed or removed later (CRM, Helpdesk ...): re-apply at once.
after_app_install = "nazem_theme.install.on_app_change"
after_app_uninstall = "nazem_theme.install.on_app_change"
