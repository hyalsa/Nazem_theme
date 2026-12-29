"""Welcome checklists of CRM and Helpdesk ("Welcome to Frappe CRM"), marked as finished.

Each app draws its own welcome panel, with its maker's name and logo, until the
person's checklist is finished. Frappe keeps that checklist in the person's own
User record (`onboarding_status`), so it is marked finished there, on the server.

	- Existing people: on install, on every migrate, and when CRM / Helpdesk is
	  installed later.
	- New people: while their account is being created.

Every list we touch carries one extra entry, `MARK`, holding what was there
before. It makes the change reversible (uninstall puts the old list back) and is
never repeated for the same person: someone who opens the checklist again from
the app's Help menu keeps it open.
"""

import json

import frappe

from nazem_theme.brand import get_brand
from nazem_theme.monitor import guard, idle

MARK = "nazem"
# app -> the name its interface stores the checklist under
CHECKLISTS = {"crm": "frappecrm", "helpdesk": "helpdesk"}


def _keys(apps):
	return [f"{CHECKLISTS[app]}_onboarding_status" for app in CHECKLISTS if app in apps]


def _read(raw):
	try:
		status = json.loads(raw) if raw else {}
	except ValueError:
		return None  # not readable: left alone
	return status if isinstance(status, dict) else None


def _is_marked(steps):
	return any(isinstance(s, dict) and s.get("name") == MARK for s in steps)


def finish(raw, keys):
	"""The same status with the given checklists finished, or None when nothing changes."""
	status = _read(raw)
	if status is None:
		return None
	changed = False
	for key in keys:
		steps = status.get(key) or []
		if not isinstance(steps, list) or _is_marked(steps):
			continue
		if steps and all(isinstance(s, dict) and s.get("completed") for s in steps):
			continue  # finished by the person
		done = [{**s, "completed": True} for s in steps if isinstance(s, dict)]
		status[key] = [*done, {"name": MARK, "completed": True, "previous": steps}]
		changed = True
	return json.dumps(status) if changed else None


def restore(raw):
	"""The status as it was before `finish`, or None when nothing changes."""
	status = _read(raw)
	if not status:
		return None
	changed = False
	for app in CHECKLISTS:
		key = f"{CHECKLISTS[app]}_onboarding_status"
		steps = status.get(key)
		if not isinstance(steps, list) or not _is_marked(steps):
			continue
		mark = next(s for s in steps if isinstance(s, dict) and s.get("name") == MARK)
		previous = mark.get("previous") or []
		if previous:
			status[key] = previous
		else:
			del status[key]
		changed = True
	return json.dumps(status) if changed else None


def _write(user, value):
	frappe.db.set_value("User", user, "onboarding_status", value, update_modified=False)


def finish_all(brand=None):
	"""Every person who can sign in to the system, for the apps installed now."""
	keys = _keys((brand or get_brand()).apps)
	if not keys or not frappe.get_meta("User").has_field("onboarding_status"):
		return
	for user in frappe.get_all(
		"User", filters={"user_type": "System User"}, fields=["name", "onboarding_status"]
	):
		value = finish(user.onboarding_status, keys)
		if value is not None:
			_write(user.name, value)


def restore_all():
	if not frappe.get_meta("User").has_field("onboarding_status"):
		return
	for user in frappe.get_all(
		"User", filters={"onboarding_status": ("like", f'%"{MARK}"%')}, fields=["name", "onboarding_status"]
	):
		value = restore(user.onboarding_status)
		if value is not None:
			_write(user.name, value)


@guard("new_user")
def on_new_user(doc, method=None):
	"""Before a new account is saved: its checklists start finished."""
	brand = get_brand()
	keys = _keys(brand.apps) if brand.enabled else []
	if not keys or not doc.meta.has_field("onboarding_status"):
		return idle()
	value = finish(doc.get("onboarding_status"), keys)
	if value is None:
		return idle()
	doc.onboarding_status = value
