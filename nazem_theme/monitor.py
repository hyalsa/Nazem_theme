"""Watching Nazem's own code, without ever stopping the system.

Every step of this app runs through `guard`. Each run ends in one of three states:

	ok      the step did its job
	missed  the step ran without error but could not do its job
	        (for example Frappe renamed a setting the step writes to)
	failed  the step raised an error; it was skipped and the system went on
	        exactly as if this app were not installed

`missed` and `failed` are written to the log file on the server
(logs/nazem_theme.log, in the bench and in the site folder) with a short code
such as NZ-3fa91c, and an email with that code is sent to the address in
Nazem Settings. A code is emailed once; if it keeps happening it is only
counted, so one fault cannot flood the inbox. A new code gets its own email.

Nothing here is reachable from the browser. Read the state from the server:

	bench --site <site> execute nazem_theme.monitor.report
	bench --site <site> execute nazem_theme.monitor.test_alert
"""

import fcntl
import functools
import hashlib
import json
import os
import time
import traceback

import frappe

LOGGED = "nazem_theme:logged:{}"  # a code written to the log recently (cache only)

ALERT_AGAIN_AFTER = 24 * 3600  # the same code is emailed again after a day at most
LOG_AGAIN_AFTER = 3600  # a repeating code is written to the log once an hour
OK_EVERY = 600  # a step that keeps working records it every 10 minutes per process

_last_ok: dict[str, float] = {}

STYLESHEETS = (
	"nazem.bundle.css",
	"nazem_links.bundle.css",
	"nazem_spa.bundle.css",
	"nazem_hrms.bundle.css",
	"nazem_crm.bundle.css",
	"nazem_helpdesk.bundle.css",
)

STEP_NAMES = {
	"boot_session": "Desk names and icons",
	"get_apps": "Apps screen",
	"update_website_context": "Website favicon",
	"after_request": "HR / CRM / Helpdesk pages",
	"maker_links": "Links to the makers' sites",
	"new_user": "Welcome checklists of a new user",
	"after_install": "Install",
	"after_migrate": "Re-apply after update",
	"before_uninstall": "Uninstall",
	"apply_brand": "Apply after saving settings",
	"language_change": "Names for a new language",
	"send_alerts": "Alert emails",
	"app_change": "Another app installed or removed",
}


# ------------------------------------------------------------------
# Guard
# ------------------------------------------------------------------
def guard(step: str, fallback=None):
	"""Run a step; on any error record it and return `fallback`, never raise."""

	def decorator(fn):
		@functools.wraps(fn)
		def wrapper(*args, **kwargs):
			frappe.local.nazem_missed = False
			frappe.local.nazem_idle = False
			frappe.local.nazem_step = step
			try:
				result = fn(*args, **kwargs)
			except Exception as e:
				_failed(step, e)
				try:
					return fallback(*args, **kwargs) if callable(fallback) else fallback
				except Exception:
					return None
			if not getattr(frappe.local, "nazem_missed", False) and not getattr(frappe.local, "nazem_idle", False):
				_ok(step)
			return result

		return wrapper

	return decorator


def idle():
	"""Called by a step that had nothing to do this time, so the run is not counted as "ok"."""
	frappe.local.nazem_idle = True


def missed(step: str | None, reason: str):
	"""Called by a step that ran but could not do its job (step None: the running step)."""
	frappe.local.nazem_missed = True
	step = step or getattr(frappe.local, "nazem_step", None) or "unknown"
	try:
		_event(step, "missed", reason, key=reason)
	except Exception:
		pass


# ------------------------------------------------------------------
# Recording
# ------------------------------------------------------------------
def _ok(step: str):
	now = time.monotonic()
	if now - _last_ok.get(f"{frappe.local.site}:{step}", -OK_EVERY) < OK_EVERY:
		return
	_last_ok[f"{frappe.local.site}:{step}"] = now
	try:
		with _state() as state:
			state["steps"][step] = {"status": "ok", "at": frappe.utils.now()}
	except Exception:
		pass


def _failed(step: str, error: Exception):
	try:
		frames = traceback.extract_tb(error.__traceback__)
		where = f"{frames[-1].filename.rsplit('/', 1)[-1]}:{frames[-1].lineno}" if frames else ""
		detail = f"{type(error).__name__}: {str(error)[:300]}"
		_event(step, "failed", detail, key=f"{type(error).__name__}@{where}", tb=traceback.format_exc())
	except Exception:
		pass


def _event(step: str, status: str, detail: str, key: str, tb: str | None = None):
	code = "NZ-" + hashlib.sha1(f"{step}|{status}|{key}".encode()).hexdigest()[:6]
	now = frappe.utils.now()

	with _state() as state:
		event = state["events"].get(code) or {"first": now, "count": 0, "alerted": None}
		event.update(step=step, status=status, detail=detail, last=now, count=event["count"] + 1)
		state["events"][code] = event
		state["steps"][step] = {"status": status, "at": now, "code": code}
		alerted = event.get("alerted")
		due = not alerted or frappe.utils.time_diff_in_seconds(now, alerted) > ALERT_AGAIN_AFTER
		if step != "send_alerts" and due and code not in state["pending"]:
			event["alerted"] = now
			state["pending"].append(code)
		count = event["count"]

	if not frappe.cache.get_value(LOGGED.format(code)):
		frappe.cache.set_value(LOGGED.format(code), 1, expires_in_sec=LOG_AGAIN_AFTER)
		line = f"{code} | {status} | {step} | {detail} | seen {count} time(s)"
		if tb:
			line += "\n" + tb
		_logger().error(line) if status == "failed" else _logger().warning(line)


# State lives in a small file in the site's private folder, so it survives
# "bench clear-cache" and restarts. Written only on events and every few minutes.
class _state:
	def __enter__(self):
		folder = frappe.get_site_path("private", "nazem_theme")
		os.makedirs(folder, exist_ok=True)
		self.path = os.path.join(folder, "state.json")
		self.lock = open(os.path.join(folder, "state.lock"), "w")
		fcntl.flock(self.lock, fcntl.LOCK_EX)
		try:
			with open(self.path) as f:
				self.data = json.load(f)
		except (OSError, ValueError):
			self.data = {}
		for k, empty in (("steps", {}), ("events", {}), ("pending", [])):
			self.data.setdefault(k, empty)
		return self.data

	def __exit__(self, exc_type, exc, tb):
		try:
			if exc_type is None:
				tmp = self.path + ".tmp"
				with open(tmp, "w") as f:
					json.dump(self.data, f, ensure_ascii=False, indent=1)
				os.replace(tmp, self.path)
		finally:
			fcntl.flock(self.lock, fcntl.LOCK_UN)
			self.lock.close()
		return False


def forget_state():
	"""Uninstall: remove the state file. The log file stays as a record."""
	import shutil

	shutil.rmtree(frappe.get_site_path("private", "nazem_theme"), ignore_errors=True)


def _logger():
	return frappe.logger("nazem_theme", allow_site=True, file_count=10)


# ------------------------------------------------------------------
# Email alerts (scheduler, so nothing is written during a page request)
# ------------------------------------------------------------------
@guard("send_alerts")
def send_alerts():
	email = _alert_email()
	with _state() as state:
		codes, state["pending"] = state["pending"][:50], state["pending"][50:]
		events = {code: dict(state["events"].get(code) or {}) for code in codes}
		if codes and not email:
			state["pending"] = codes + state["pending"]  # kept until an address is set
	if not codes:
		return idle()
	if not email:
		_logger().warning("alerts | no alert email in Nazem Settings, waiting: " + ", ".join(codes))
		return

	unsent = []
	for code in codes:
		event = events[code]
		sent = _send(
			email,
			subject=f"Nazem alert {code} on {frappe.local.site}",
			lines=[
				("Site", frappe.local.site),
				("Code", code),
				("State", event.get("status", "")),
				("Part", STEP_NAMES.get(event.get("step"), event.get("step", ""))),
				("Time", event.get("last", "")),
			],
		)
		if not sent:
			unsent.append(code)
	if unsent:
		# No outgoing email account yet, or the mail server refused: try again next run.
		with _state() as state:
			state["pending"] = unsent + [c for c in state["pending"] if c not in unsent]


def _alert_email() -> str | None:
	if not frappe.db.exists("DocType", "Nazem Settings"):
		return None
	return (frappe.db.get_single_value("Nazem Settings", "alert_email") or "").strip() or None


def _send(email: str, subject: str, lines: list[tuple[str, str]]):
	"""A short email: no code, paths or error text, only what identifies the event."""
	rows = "".join(
		f"<tr><td style='padding:2px 12px 2px 0;color:#667'>{frappe.utils.escape_html(k)}</td>"
		f"<td>{frappe.utils.escape_html(str(v))}</td></tr>"
		for k, v in lines
	)
	message = (
		f"<table>{rows}</table><p style='color:#667'>Details are in logs/nazem_theme.log on the server, "
		f"or run: bench --site {frappe.utils.escape_html(frappe.local.site)} execute nazem_theme.monitor.report</p>"
	)
	try:
		frappe.sendmail(recipients=[email], subject=subject, message=message, now=False)
		return True
	except Exception as e:
		_failed("send_alerts", e)
		return False


# ------------------------------------------------------------------
# Server commands (bench execute); not reachable from the browser
# ------------------------------------------------------------------
def report():
	"""Print the state of every step and every recorded event."""
	from nazem_theme.brand import get_brand

	out = [f"Nazem Theme on {frappe.local.site}", ""]
	try:
		brand = get_brand()
		out.append(f"Brand enabled: {'yes' if brand.enabled else 'no'}")
		out.append("Apps branded: " + ", ".join(f"{a} -> {e['label']}" for a, e in brand.apps.items()))
	except Exception as e:
		out.append(f"Brand settings could not be read: {type(e).__name__}")
	out.append(f"Alert email: {_alert_email() or 'NOT SET'}")
	out += ["", "Steps (last state):"]

	with _state() as state:
		steps, events, pending = state["steps"], state["events"], state["pending"]
	for step, name in STEP_NAMES.items():
		state = steps.get(step)
		if not state:
			out.append(f"  ..      {name:30} not run yet")
		else:
			code = f"  {state['code']}" if state.get("code") else ""
			out.append(f"  {state['status']:7} {name:30} {state['at']}{code}")

	out += ["", f"Events ({len(events)}), alerts waiting to be sent: {len(pending)}"]
	for code, e in sorted(events.items(), key=lambda kv: kv[1].get("last", ""), reverse=True):
		out.append(f"  {code}  {e['status']:7} {e['step']:22} x{e['count']:<5} last {e['last']}")
		out.append(f"           {e['detail']}")
	if not events:
		out.append("  none")
	out += ["", "Setup and conflicts:"]
	out += [f"  {state:7} {text}" for state, text in _environment()]
	out += ["", "Full tracebacks: logs/nazem_theme.log"]
	print("\n".join(out))


def _environment() -> list[tuple[str, str]]:
	"""Things outside this app that decide whether it works: other apps' hooks, the build, workers, email."""
	rows = []

	def add(ok, good, bad):
		rows.append(("ok", good) if ok else ("warn", bad))

	try:
		from frappe.utils import get_assets_json

		built = get_assets_json()
		missing = [n for n in STYLESHEETS if not built.get(n)]
		add(not missing, "Stylesheets are built", f"Not built: {', '.join(missing)}. Run: bench build --app nazem_theme")

		override = (frappe.get_hooks("override_whitelisted_methods") or {}).get("frappe.apps.get_apps") or []
		winner = override[-1] if override else None
		add(
			winner == "nazem_theme.runtime.get_apps",
			"Apps screen: Nazem answers frappe.apps.get_apps",
			f"Another app answers frappe.apps.get_apps ({winner}); app names on the apps screen may not change",
		)

		for hook in ("boot_session", "update_website_context", "after_request"):
			chain = frappe.get_hooks(hook) or []
			ours = [h for h in chain if h.startswith("nazem_theme.")]
			add(
				bool(ours) and chain[-1] == ours[-1],
				f"{hook}: Nazem runs last ({len(chain)} in the chain)",
				f"{hook}: an app runs after Nazem and may undo it: {chain[chain.index(ours[-1]) + 1 :] if ours else chain}",
			)

		from frappe.utils.scheduler import is_scheduler_disabled

		add(not is_scheduler_disabled(verbose=False), "Scheduler is on (alert emails can leave)",
			"Scheduler is OFF: alert emails will not be sent. Run: bench --site <site> enable-scheduler")

		has_mail = bool(frappe.db.exists("Email Account", {"enable_outgoing": 1, "default_outgoing": 1}))
		add(has_mail, "Default outgoing email account exists", "No default outgoing Email Account: alert emails cannot be sent")
		add(bool(_alert_email()), "Alert email is set", "Alert email is not set in Nazem Settings")

		add(
			not frappe.conf.get("server_script_enabled"),
			"Server scripts are disabled (Nazem Settings stay Administrator-only)",
			"Server scripts are ENABLED: a System Manager can read or change Nazem Settings through the System Console",
		)
	except Exception as e:
		rows.append(("warn", f"Could not finish the checks: {type(e).__name__}: {e}"))
	return rows


def test_alert():
	"""Send a test email to the alert address."""
	email = _alert_email()
	if not email:
		print("No alert email in Nazem Settings.")
		return
	if _send(email, f"Nazem test alert on {frappe.local.site}", [("Site", frappe.local.site), ("Test", "OK")]):
		frappe.db.commit()
		print(f"Test email queued to {email}. It leaves with the next email queue run.")
	else:
		print("Could not queue the email. Is an outgoing Email Account set up? See logs/nazem_theme.log")


def clear_events():
	"""Forget recorded events (after a problem is fixed)."""
	with _state() as state:
		state.clear()
	print("Cleared.")


# ------------------------------------------------------------------
# Permission: Nazem Settings is for the Administrator account only
# ------------------------------------------------------------------
def only_administrator(doc=None, ptype=None, user=None, *args, **kwargs):
	return (user or frappe.session.user) == "Administrator"
