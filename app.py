'''
Author:     Mohd Rizwan
License:    MIT License
            https://opensource.org/license/mit
GitHub:     https://github.com/Rizwansaifi571/Linkedin-AutoApply-Bot

Local "control panel" web app. It lets a non-technical person configure and run
the tool from a browser instead of editing Python files and using a terminal.

IMPORTANT - how configuration works:
  * This app reads/writes ONLY `user_config.json` at the project root.
  * It NEVER edits the config/*.py files.
  * The config/*.py modules load user_config.json over their built-in defaults
    (see config/_overrides.py), so saving here changes the tool's behaviour
    while leaving the classic "edit the .py files" workflow intact. With no
    user_config.json present the tool behaves exactly as it always has.

SECURITY: this app handles LinkedIn credentials, so it binds to 127.0.0.1 only
(never 0.0.0.0) and runs with debug OFF. Do not change these.
'''

from flask import Flask, request, jsonify, render_template
import csv
from datetime import datetime
import os
import sys
import json
import copy
import signal
import subprocess
import threading
import time
import importlib

import config_schema
from config import _overrides
from modules import contacts, job_search, updater

app = Flask(__name__)


@app.before_request
def _only_this_panel():
    """
    Refuse other websites open in the same browser: they could otherwise read the saved
    password or start the bot. Browsers send Origin with every such request. The Host check
    stops a site that points its own domain name at 127.0.0.1.
    """
    own = request.host_url.rstrip('/')
    if request.host.split(':')[0] not in ('127.0.0.1', 'localhost') or request.headers.get('Origin', own) != own:
        return jsonify({"error": "Only the control panel on this computer can do this."}), 403


# Project root is the folder this file lives in.
ROOT = os.path.dirname(os.path.abspath(__file__))
USER_CONFIG_PATH = _overrides.USER_CONFIG_PATH
LOG_PATH = os.path.join(ROOT, ".bot_run.log")
PID_PATH = os.path.join(ROOT, ".bot_run.pid")

PATH = 'all excels/'


# ===========================================================================
# Default config values (the pristine config/*.py defaults, ignoring any
# user_config.json). Captured once at startup so /api/config can always show
# "default overlaid with the user's current saved values".
# ===========================================================================
def _load_defaults() -> dict:
    '''
    Import each config module with overrides temporarily disabled, so we read
    the untouched Python defaults regardless of whether user_config.json exists
    right now. Returns {config_module: {key: default_value}}.
    '''
    original_loader = _overrides.load_user_config
    _overrides.load_user_config = lambda: {}
    try:
        import config.secrets as _secrets
        import config.personals as _personals
        import config.questions as _questions
        import config.search as _search
        import config.settings as _settings
        modules = {
            "secrets": _secrets,
            "personals": _personals,
            "questions": _questions,
            "search": _search,
            "settings": _settings,
        }
        # Reload in case they were already imported (with real overrides) earlier.
        for module in modules.values():
            importlib.reload(module)
        defaults = {}
        for field in config_schema.iter_fields():
            module_name = field["config_module"]
            key = field["key"]
            module = modules.get(module_name)
            defaults.setdefault(module_name, {})[key] = getattr(module, key, None)
        return defaults
    finally:
        _overrides.load_user_config = original_loader


DEFAULTS = _load_defaults()


# ===========================================================================
# Config API helpers
# ===========================================================================
def _effective_config() -> dict:
    '''
    Return {config_module: {key: value}} of the pristine defaults overlaid with
    the CURRENT contents of user_config.json (re-read from disk on every call).
    Only keys defined in config_schema are included.
    '''
    effective = copy.deepcopy(DEFAULTS)
    user = _overrides.load_user_config()
    for field in config_schema.iter_fields():
        module_name = field["config_module"]
        key = field["key"]
        section = user.get(module_name)
        if isinstance(section, dict) and key in section:
            effective[module_name][key] = section[key]
    return effective


def _coerce(field_type: str, value):
    '''
    Coerce an incoming JSON value into the type declared for the field in the
    schema. Raises ValueError on invalid numbers so the caller can reject them.
    '''
    if field_type in ("text", "password", "textarea", "select"):
        return "" if value is None else str(value)

    if field_type == "number":
        if isinstance(value, bool):
            raise ValueError("expected a number, got a boolean")
        if isinstance(value, (int, float)):
            number = value
        else:
            text = str(value).strip()
            if text == "":
                raise ValueError("expected a number, got an empty value")
            number = float(text)
        # The bot refuses to start with anything but whole numbers (modules/validator.py).
        if number != number or number in (float("inf"), float("-inf")) or int(number) != number:
            raise ValueError("use a whole number, without a decimal part")
        return int(number)

    if field_type == "bool":
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in ("true", "1", "yes", "on")

    if field_type == "list":
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip() != ""]
        text = str(value).strip()
        if text == "":
            return []
        return [item.strip() for item in text.split(",") if item.strip() != ""]

    # Unknown type: pass through untouched.
    return value


# ===========================================================================
# Bot subprocess management (run / stop / status / logs)
# ===========================================================================
_bot_proc = None
_bot_kind = 'apply'       # or 'outreach': both use the same browser profile, so only one runs at a time
_bot_lock = threading.Lock()


def _bot_command():
    '''The command used to launch the bot. Isolated so tests can monkeypatch it.'''
    return [sys.executable, os.path.join(ROOT, "runAiBot.py")]


def _launch(command: list, log_path: str, kind: str) -> None:
    '''Start `command` with its output in `log_path`. Call with _bot_lock held.'''
    global _bot_proc, _bot_kind
    popen_kwargs = {"cwd": ROOT, "stderr": subprocess.STDOUT}
    if os.name == "nt":
        popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        if kind == 'outreach':
            # Its own console, so closing the start window doesn't kill it and leave Chrome behind.
            popen_kwargs["creationflags"] |= subprocess.CREATE_NO_WINDOW
    else:
        popen_kwargs["start_new_session"] = True
    if kind == 'outreach':
        popen_kwargs["stdin"] = subprocess.PIPE         # breaks when this app ends, which tells it to close the browser
    # Truncate the log at the start of each run.
    _bot_proc = subprocess.Popen(command, stdout=open(log_path, "w", encoding="utf-8"), **popen_kwargs)
    _bot_kind = kind


def _is_running() -> bool:
    '''True if the tracked bot subprocess exists and has not exited.'''
    global _bot_proc
    if _bot_proc is None:
        return False
    if _bot_proc.poll() is None:
        return True
    # Process has exited; clean up tracking + PID file.
    _bot_proc = None
    _remove_pid_file()
    return False


def _remove_pid_file():
    try:
        os.remove(PID_PATH)
    except OSError:
        pass


def _terminate(proc) -> None:
    '''Terminate the subprocess and, where feasible, its child processes.'''
    if proc is None or proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            # Kill the whole process tree on Windows.
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        else:
            # We launched with start_new_session=True, so the child is its own
            # process-group leader; signal the whole group.
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                proc.terminate()
    except Exception:
        try:
            proc.terminate()
        except Exception:
            pass
    # Give it a moment, then force-kill if still alive.
    try:
        proc.wait(timeout=5)
    except Exception:
        try:
            if os.name != "nt":
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            else:
                proc.kill()
        except Exception:
            pass


@app.route('/')
def home():
    """Serve the control panel single-page app."""
    return render_template('control_panel.html')


@app.route('/history')
def history():
    """Serve the applied-jobs history page."""
    return render_template('index.html')


# The applied-jobs history CSV the bot writes, and how its columns map to the JSON
# keys the history page consumes.
_HISTORY_CSV = 'all_applied_applications_history.csv'
_HISTORY_FIELDS = {
    'Job ID': 'Job_ID',
    'Title': 'Title',
    'Company': 'Company',
    'HR Name': 'HR_Name',
    'HR Link': 'HR_Link',
    'Job Link': 'Job_Link',
    'External Job link': 'External_Job_link',
    'Date Applied': 'Date_Applied',
    'Work Location': 'Work_Location',
    'Work Style': 'Work_Style',
}
# Written by modules/outreach.py. Read here with plain csv: importing that module would load
# Selenium and open the bot's log file from this process too.
_OUTREACH_CSV = 'outreach_history.csv'


def _read_csv(name: str) -> list:
    """All rows of one of the bot's history files, [] when it doesn't exist yet."""
    path = os.path.join(PATH, name)
    if not os.path.exists(path):
        return []
    with open(path, 'r', encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def _people(jobs: list) -> dict:
    """{key: person} for everyone known, see modules/contacts.py."""
    return contacts.build_people(jobs, _read_csv(_OUTREACH_CSV),
                                 contacts.load_json(os.path.join(PATH, 'linkedin_network.json')))


@app.route('/applied-jobs', methods=['GET'])
def get_applied_jobs():
    """Return the applied-jobs history as JSON for the history page."""
    csv_path = os.path.join(PATH, _HISTORY_CSV)
    if not os.path.exists(csv_path):
        return jsonify({"error": "No applications history found yet."}), 404
    try:
        rows = _read_csv(_HISTORY_CSV)
        by_job = {}
        for person in _people(rows).values():
            for job in person['Jobs']:
                by_job.setdefault(job['Job_ID'], []).append(person)
        jobs = []
        for row in rows:
            job = {key: row.get(col, '') for col, key in _HISTORY_FIELDS.items()}
            job['People'] = by_job.get(job['Job_ID'], [])
            jobs.append(job)
        return jsonify(jobs)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/applied-jobs/<job_id>', methods=['PUT'])
def mark_job_applied(job_id):
    """Stamp one job's 'Date Applied' (matched by Job ID) with the current time."""
    csv_path = os.path.join(PATH, _HISTORY_CSV)
    if not os.path.exists(csv_path):
        return jsonify({"error": f"History file not found at {csv_path}"}), 404
    try:
        with open(csv_path, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            columns = reader.fieldnames
            rows = list(reader)
        matched = False
        for row in rows:
            if row.get('Job ID') == job_id:
                row['Date Applied'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                matched = True
        if not matched:
            return jsonify({"error": f"Job ID {job_id} not found"}), 404
        with open(csv_path, 'w', encoding='utf-8', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=columns)
            writer.writeheader()
            writer.writerows(rows)
        return jsonify({"message": "Date Applied updated."}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ===========================================================================
# Contacting people from the applied-jobs page (runOutreach.py does the work)
# ===========================================================================
# LinkedIn restricts accounts that do a lot in one go. Requests have their own daily limit.
_MOST_PER_RUN = {'message': 25, 'follow_up': 25, 'withdraw': 50}


def _outreach_command():
    '''The command that works through outreach_task.json. Isolated so tests can monkeypatch it.'''
    return [sys.executable, os.path.join(ROOT, "runOutreach.py"), os.path.abspath(PATH)]


def _progress() -> dict:
    return contacts.load_json(os.path.join(PATH, 'outreach_progress.json'))


def _is_busy() -> bool:
    """Is something being done right now? An open LinkedIn window waiting for a task is not."""
    return _is_running() and (_bot_kind == 'apply' or not _progress().get('finished'))


def _give_task(task: dict) -> None:
    """Hand the task to the LinkedIn window that is still open, or open one. Call with _bot_lock held."""
    for name in ('outreach_stop', 'outreach_quit'):
        try:
            os.remove(os.path.join(PATH, name))
        except FileNotFoundError:
            pass
    waiting = _is_running()
    task["id"] = str(time.time_ns())
    contacts.save_json(os.path.join(PATH, 'outreach_progress.json'),
                       {"action": task["action"], "total": len(task["people"]), "results": [], "finished": False, "message": ""})
    contacts.save_json(os.path.join(PATH, 'outreach_task.json'), task)
    if waiting:
        # The window may have been closed a moment ago, so make sure the task was picked up.
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and _is_running():
            if _progress().get('started'):
                return
            time.sleep(0.2)
        _terminate(_bot_proc)
    _launch(_outreach_command(), os.path.join(PATH, 'outreach_run.log'), 'outreach')


def _close_waiting_browser() -> None:
    """The bot needs the browser profile: close the LinkedIn window that waits for a task. Call with _bot_lock held."""
    open(os.path.join(PATH, 'outreach_quit'), 'w').close()
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and _is_running():
        time.sleep(0.2)
    _terminate(_bot_proc)


@app.route('/api/outreach', methods=['GET'])
def api_outreach():
    """Everyone known, what is running, and the texts and limits from the settings."""
    settings, personal = _effective_config()['settings'], _effective_config()['personals']
    with _bot_lock:
        running, busy = _is_running(), _is_busy()
        progress = _progress()
    return jsonify({
        "running": busy and _bot_kind == 'outreach',
        "bot_running": busy and _bot_kind == 'apply',
        "browser_open": running and _bot_kind == 'outreach',
        "progress": progress,
        "people": list(_people(_read_csv(_HISTORY_CSV)).values()),
        "synced_at": contacts.load_json(os.path.join(PATH, 'linkedin_network.json')).get('synced_at', ''),
        "sent_today": contacts.invites_sent_on(_read_csv(_OUTREACH_CSV), datetime.now().strftime('%Y-%m-%d')),
        "daily_limit": settings['max_connect_requests_per_day'],
        "most_per_run": _MOST_PER_RUN,
        "note": settings['connect_request_message'],
        "message": settings['hr_direct_message'],
        "referral": settings['hr_referral_message'],
        "follow_up": settings['hr_follow_up_message'],
        "allow_without_note": settings['connect_without_note'],
        "my_name": _my_name(personal),
    })


def _my_name(personal: dict) -> str:
    return ' '.join(filter(None, (personal['first_name'], personal['middle_name'], personal['last_name'])))


@app.route('/api/outreach', methods=['POST'])
def api_outreach_start():
    """
    Start {action: connect|message|follow_up|withdraw|refresh, keys: [...], template, allow_without_note}.
    Only people the page may act on are accepted, and never more than today's limit.
    """
    data = request.get_json(silent=True)
    action = data.get('action') if isinstance(data, dict) else None
    if action not in ('connect', 'message', 'follow_up', 'withdraw', 'refresh'):
        return jsonify({"error": "Unknown action."}), 400
    known = _people(_read_csv(_HISTORY_CSV))
    task = {"action": action, "people": [], "template": str(data.get('template') or '').strip(),
            "allow_without_note": data.get('allow_without_note') is True,
            # The settings may have changed since the LinkedIn window was opened.
            "my_name": _my_name(_effective_config()['personals']),
            "daily_limit": _effective_config()['settings']['max_connect_requests_per_day']}
    if action == 'refresh':
        task["known"] = list(known)
        task["messaged"] = [p for p in known.values() if p["Status"] in (contacts.MESSAGED, contacts.FOLLOWED_UP)]
    else:
        keys = data.get('keys') if isinstance(data.get('keys'), list) else []
        task["people"] = [known[k] for k in dict.fromkeys(map(str, keys)) if k in known and action in known[k]["Can"]]
        if not task["people"]:
            return jsonify({"error": "Nobody in this selection can get that. Reload the page and try again."}), 400
        if action in ('message', 'follow_up') and not task["template"]:
            return jsonify({"error": "Write a message first."}), 400
        most = _MOST_PER_RUN.get(action)
        if action == 'connect':
            sent = contacts.invites_sent_on(_read_csv(_OUTREACH_CSV), datetime.now().strftime('%Y-%m-%d'))
            most = max(0, task["daily_limit"] - sent)
            if not most:
                return jsonify({"error": "Today's limit for connection requests is reached. Continue tomorrow."}), 400
        task["people"] = task["people"][:most]
    with _bot_lock:
        if _is_busy():
            return jsonify({"error": "The bot is applying to jobs. Stop it first, both use the same browser."
                            if _bot_kind == 'apply' else "This is already running."}), 409
        try:
            _give_task(task)
        except Exception as err:
            return jsonify({"error": str(err)}), 500
    return jsonify({"running": True, "total": len(task["people"])})


# ===========================================================================
# Control-panel API
# ===========================================================================
@app.route('/api/schema', methods=['GET'])
def api_schema():
    '''Returns the field schema the UI renders its forms from.'''
    return jsonify(config_schema.SCHEMA)


@app.route('/api/config', methods=['GET'])
def api_get_config():
    '''
    Returns the effective config: pristine defaults overlaid with the current
    user_config.json, grouped by config module (secrets, personals, questions,
    search, settings).
    '''
    return jsonify(_effective_config())


@app.route('/api/config', methods=['POST'])
def api_save_config():
    '''
    Accepts {config_module: {key: value}}, validates against the schema, coerces
    each value to its declared type, rejects unknown modules/keys, merges into
    user_config.json (read-modify-write) and returns the full saved config.
    '''
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Expected a JSON object of {section: {key: value}}"}), 400

    valid = config_schema.valid_keys()
    unknown = []
    coerced = {}

    for section, values in payload.items():
        if not isinstance(values, dict):
            return jsonify({"error": f"Section '{section}' must be an object"}), 400
        if section not in valid:
            unknown.append(section)
            continue
        for key, value in values.items():
            field = valid[section].get(key)
            if field is None:
                unknown.append(f"{section}.{key}")
                continue
            try:
                value = _coerce(field["type"], value)
                lowest = config_schema.NUMBER_MINIMUM.get(key, 0)
                if field["type"] == "number" and value < lowest:
                    raise ValueError(f"the lowest number allowed is {lowest}")
                coerced.setdefault(section, {})[key] = value
            except ValueError as err:
                return jsonify({"error": f"{field['label']}: {err}.", "key": key}), 400

    if unknown:
        return jsonify({"error": "Unknown settings rejected", "unknown": unknown}), 400

    # Read-modify-write user_config.json.
    current = _overrides.load_user_config()
    for section, values in coerced.items():
        target = current.get(section)
        if not isinstance(target, dict):
            target = {}
        target.update(values)
        current[section] = target

    try:
        with open(USER_CONFIG_PATH, "w", encoding="utf-8") as file:
            json.dump(current, file, indent=2, ensure_ascii=False)
    except OSError as err:
        return jsonify({"error": f"Could not save settings: {err}"}), 500

    return jsonify(current)


@app.route('/api/search-preview', methods=['POST'])
def api_search_preview():
    '''
    What LinkedIn will be asked, for the search settings on the page (saved or not): the
    filters in words, one link per search term, and the settings a pasted filter replaces.
    '''
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Expected a JSON object of {key: value}"}), 400
    options = _effective_config()["search"]
    for key, field in config_schema.valid_keys()["search"].items():
        if payload.get(key) is not None:
            try:
                options[key] = _coerce(field["type"], payload[key])
            except ValueError:
                pass                        # still being typed: preview with the saved value
    description = options["job_description"].strip()
    return jsonify({
        "filters": job_search.describe(options),
        "replaced": job_search.replaced_by_pasted(options),
        "searches": [{"term": term, "url": job_search.search_url(term, options)}
                     for term in ([description] if description else options["search_terms"])],
    })


@app.route('/api/run', methods=['POST'])
def api_run():
    '''Starts the bot as a subprocess if it isn't already running.'''
    with _bot_lock:
        if _is_running() and _bot_kind == 'outreach':
            if _is_busy():
                return jsonify({"running": False, "error": "The bot is contacting people right now. Start again when that is done."}), 409
            _close_waiting_browser()
        if _is_running():
            return jsonify({"running": True, "pid": _bot_proc.pid,
                            "message": "The tool is already running."})
        try:
            _launch(_bot_command(), LOG_PATH, 'apply')
        except Exception as err:
            return jsonify({"running": False, "error": str(err)}), 500
        try:
            with open(PID_PATH, "w", encoding="utf-8") as pid_file:
                pid_file.write(str(_bot_proc.pid))
        except OSError:
            pass
        return jsonify({"running": True, "pid": _bot_proc.pid})


@app.route('/api/stop', methods=['POST'])
def api_stop():
    '''Stops the running bot subprocess (and its children where possible).'''
    global _bot_proc
    with _bot_lock:
        if _is_running() and _bot_kind == 'outreach':
            if not _is_busy():
                return jsonify({"running": False})      # a window that only waits stays open
            # Let it finish the current person: killed between sending and saving, that person
            # would look like nobody ever wrote to them.
            open(os.path.join(PATH, 'outreach_stop'), 'w').close()
            return jsonify({"running": True, "stopping": True})
        if _bot_proc is not None:
            _terminate(_bot_proc)
            _bot_proc = None
        _remove_pid_file()
        return jsonify({"running": False})


@app.route('/api/status', methods=['GET'])
def api_status():
    '''Reports whether the bot subprocess is currently running.'''
    with _bot_lock:
        running = _is_busy()
        pid = _bot_proc.pid if (running and _bot_proc is not None) else None
    resume = _effective_config()["questions"]["default_resume_path"]
    return jsonify({"running": running, "pid": pid, "kind": _bot_kind,
                    "resume_found": os.path.isfile(os.path.join(ROOT, resume))})


@app.route('/api/logs', methods=['GET'])
def api_logs():
    '''
    Returns the run log starting from byte offset ?offset=N, plus the byte
    offset to read from next time. The UI polls this while the bot runs.
    '''
    try:
        offset = int(request.args.get("offset", 0))
    except (TypeError, ValueError):
        offset = 0
    if offset < 0:
        offset = 0
    if not os.path.exists(LOG_PATH):
        return jsonify({"content": "", "next_offset": 0})
    try:
        with open(LOG_PATH, "rb") as log_file:
            log_file.seek(0, os.SEEK_END)
            size = log_file.tell()
            if offset > size:
                # Log was truncated (a new run started); start over.
                offset = 0
            log_file.seek(offset)
            data = log_file.read()
        content = data.decode("utf-8", errors="replace")
        return jsonify({"content": content, "next_offset": offset + len(data)})
    except OSError as err:
        return jsonify({"content": "", "next_offset": offset, "error": str(err)})


# ===========================================================================
# Update check (see modules/updater.py)
# ===========================================================================
def _freeze_config() -> None:
    '''
    Copy the settings the tool is using RIGHT NOW into user_config.json, before
    an update rewrites the config/*.py files.

    For control-panel users this is a no-op: their values are already in the
    JSON. For someone who configured the old way by hand-editing config/*.py it
    is what stops the update reverting them to the shipped defaults, because
    config/_overrides.py re-applies the JSON over whatever `git pull` writes.

    ponytail: this pins every schema key to today's value, so a later change to
    a shipped default stops reaching that user. Acceptable - a hand-edited file
    was already pinned. Freeze only the keys that differ from HEAD if it bites.
    '''
    current = _overrides.load_user_config()
    for section, values in _effective_config().items():
        if not isinstance(current.get(section), dict):
            current[section] = {}
        for key, value in values.items():
            current[section].setdefault(key, value)
    with open(USER_CONFIG_PATH, "w", encoding="utf-8") as file:
        json.dump(current, file, indent=2, ensure_ascii=False)


@app.route('/api/update-check', methods=['GET'])
def api_update_check():
    '''
    The local version vs the published one. Reports "no update" rather than an
    error when the check fails, so being offline is invisible to the user. The
    UI calls this after the page is interactive, so it never delays startup.
    '''
    latest = updater.latest_version()
    current = updater.current_version()
    return jsonify({"current": current, "latest": latest,
                    "update_available": updater.is_newer(latest, current)})


@app.route('/api/update', methods=['POST'])
def api_update():
    '''Saves the live settings, then fast-forwards this clone to the newest commit.'''
    try:
        _freeze_config()
    except OSError as err:
        return jsonify({"ok": False,
                        "message": "Could not save your settings first: %s" % err}), 500
    return jsonify(updater.self_update())


def _resolve_port(preferred: int = 5000) -> int:
    '''
    Pick a port to serve on. Honors the PORT environment variable (the launcher
    scripts set it). Otherwise tries `preferred`, and if that's taken - e.g. port
    5000 is used by AirPlay Receiver on macOS - asks the OS for any free port so
    the panel always starts instead of crashing with "address already in use".
    '''
    import socket
    requested = os.environ.get("PORT", "").strip()
    if requested.isdigit():
        return int(requested)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        try:
            probe.bind(("127.0.0.1", preferred))
            return preferred
        except OSError:
            pass
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


if __name__ == '__main__':
    # SECURITY: localhost only, debug OFF. This app handles credentials.
    port = _resolve_port(5000)
    url = "http://127.0.0.1:%d" % port
    print(
        "\n  Control panel ready at:  %s\n"
        "  Keep this window open while you use the tool; close it to stop.\n" % url,
        flush=True,
    )
    # The launcher scripts set PANEL_OPEN_BROWSER=1 so the browser opens itself,
    # to the right port, cross-platform. Running `python app.py` by hand won't.
    if os.environ.get("PANEL_OPEN_BROWSER", "").strip() not in ("", "0", "false", "False"):
        import threading
        import webbrowser
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    app.run(host="127.0.0.1", port=port, debug=False)
