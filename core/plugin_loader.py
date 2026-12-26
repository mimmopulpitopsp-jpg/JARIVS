"""
Plugin discovery, validation, collision detection, and dispatch.

Discovery runs once (JarvisLive.__init__ calls discover_plugins()); the resulting
PluginRegistry is cached for the process lifetime. Enable/disable state is re-read
from config on every call to get_tool_declarations() / run() / list_for_ui(), so
toggling a plugin does not require restarting the app or re-importing anything.
"""
from __future__ import annotations

import importlib.util
import inspect
import re
import sys
import time
import traceback
import threading
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from memory.config_manager import plugin_enabled_snapshot, get_plugin_enabled, get_plugin_config, save_plugin_enabled

_NAME_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]{0,63}$")
_DEFAULT_PARAMS = {"type": "OBJECT", "properties": {}}

# Optional, and the same contract actions use: a plugin that takes a moment can
# say so, and the model carries on talking instead of waiting on it. See
# core/action_loader.py for what each value means.
_BEHAVIORS = ("BLOCKING", "NON_BLOCKING")
_SCHEDULING = ("WHEN_IDLE", "SILENT", "INTERRUPT")


def _opt_upper(value, allowed: tuple[str, ...]) -> Optional[str]:
    v = str(value or "").strip().upper()
    return v if v in allowed else None

def _opt_tier(value) -> Optional[str]:
    """"core" or "extra" from a declaration, or None when it did not say.

    Anything else is treated as "did not say" rather than as an error: a typo
    should fall back to the default ranking, not stop a working tool loading.
    """
    text = str(value or "").strip().lower()
    return text if text in ("core", "extra") else None


def _opt_text(value) -> Optional[str]:
    text = str(value or "").strip()
    return text or None


@dataclass
class PluginRecord:
    name: str
    description: str = ""
    parameters: dict = field(default_factory=lambda: dict(_DEFAULT_PARAMS))
    run: Optional[Callable] = None
    file: str = ""
    valid: bool = False
    error: str = ""
    settings: Optional[dict] = None   # optional PLUGIN_SETTINGS schema (config fields)
    behavior: Optional[str] = None    # None = the API's default (blocking)
    scheduling: Optional[str] = None  # None = the API's default (WHEN_IDLE)
    # Read by providers/schema.py when a small model gets a tool budget; never
    # sent to any API — main.py strips both before the Gemini config is built.
    #   tier   "core" | "extra" — this file's own opinion of whether it should
    #          survive a tight budget, instead of that being decided by the
    #          order files happen to be discovered in.
    #   brief  a short description used in place of the long one when a budget
    #          is in force. Nothing is deleted: Gemini still gets the full text.
    tier: Optional[str] = None
    brief: Optional[str] = None
    # The plugin does something JARVIS already does itself (e.g. Torvis's
    # dev_agent): not loaded, and not a fault either.
    builtin: bool = False
    # Extended Universal Plugin Manager metadata (optional, auto-inferred if absent)
    category: str = "general"
    version: str = "1.0.0"
    permissions: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    api: str = ""
    docs: str = ""
    duplicate_group: str = ""
    # Live runtime telemetry
    active_calls: int = 0
    call_count: int = 0
    error_count: int = 0
    last_error: str = ""
    last_run_at: str = ""
    last_duration_ms: int = 0


_DUPLICATE_GROUPS = {
    "god_eye.py": "gods_eye",
    "gods_eye_view.py": "gods_eye",
    "gods_eye_view_2.py": "gods_eye",
    "planet_watch.py": "planet_watch",
    "planet_watch_2.py": "planet_watch",
    "netradar.py": "network_radar",
    "network_radar.py": "network_radar",
    "google-workspace.py": "google_workspace",
    "gmail_control.py": "google_workspace",
    "calendar_control.py": "google_workspace",
}


def _infer_category(name: str, file: str, description: str) -> str:
    text = f"{name} {file} {description}".lower()
    if any(k in text for k in ("home_assistant", "smart plug", "domotic", "switch", "smart home")):
        return "smart_home"
    if any(k in text for k in ("gmail", "calendar", "google_workspace", "obsidian", "excel", "document")):
        return "productivity"
    if any(k in text for k in ("whatsapp", "call_assistant", "discord", "telegram", "chat_takeover", "notification")):
        return "communication"
    if any(k in text for k in ("youtube", "radio", "stream", "media_downloader", "video_summarizer")):
        return "media"
    if any(k in text for k in ("face_lock", "network_radar", "netradar", "task_killer", "disk_map", "electricity")):
        return "system_security"
    if any(k in text for k in ("holo", "globe", "planet", "sistema_solare", "god_eye", "gods_eye", "body_lab", "lens")):
        return "visual_hud"
    return "general"


class PluginRegistry:
    def __init__(self, plugins: dict[str, PluginRecord], logger: Callable[[str], None],
                 notify: Callable[[str], None] | None = None):
        self._metrics = threading.Lock()
        self._plugins = plugins          # name -> PluginRecord, VALID entries only
        self._all_records: list[PluginRecord] = []   # valid + invalid, for UI listing
        self._logger = logger
        # Where user-facing notices go. `logger` is the console transcript and
        # carries everything; `notify` reaches the activity log, so only things
        # the user has to know about are sent to it. Defaults to dropping them,
        # which keeps every existing single-sink caller working unchanged.
        self._notify = notify or (lambda _msg: None)

    # -- called by main.py at LiveConnectConfig build time --
    def get_tool_declarations(self) -> list[dict]:
        enabled = plugin_enabled_snapshot()
        decls = []
        for name, rec in self._plugins.items():
            if enabled.get(name, True):
                decl = {
                    "name": rec.name,
                    "description": rec.description,
                    "parameters": deepcopy(rec.parameters),
                }
                if rec.behavior:
                    decl["behavior"] = rec.behavior
                # Budget metadata. NOT part of any API's schema — main.py calls
                # providers.schema.strip_meta() before the Gemini config is
                # built, and budget() consumes them on the local-engine path.
                if rec.tier:
                    decl["tier"] = rec.tier
                if rec.brief:
                    decl["brief"] = rec.brief
                decls.append(decl)
        return decls

    def has(self, name: str) -> bool:
        return name in self._plugins

    def scheduling(self, name: str) -> Optional[str]:
        """How this plugin's result should re-enter the conversation, if it said."""
        rec = self._plugins.get(name)
        return rec.scheduling if rec else None

    # -- called by main.py from _execute_tool's else branch --
    def run(self, name: str, parameters: dict, player=None, session_memory=None) -> str:
        rec = self._plugins.get(name)
        if rec is None or not rec.valid:
            return f"Plugin '{name}' is not available."
        if not get_plugin_enabled(name):
            return f"The '{name}' plugin is currently disabled."
        try:
            from core.security_center import is_plugin_action_allowed, audit_event
            allowed = is_plugin_action_allowed(name, "execute")
        except Exception:
            return f"Impossibile verificare i permessi di {name}. Operazione annullata."
        if not allowed:
            try:
                audit_event("plugin_blocked", name, actor="security_policy", status="denied")
            except Exception:
                pass
            return f"The '{name}' plugin is blocked by Security Center permissions."
        if not isinstance(parameters, dict):
            return f"Parametri non validi per {name}."
        t0 = time.monotonic()
        with self._metrics:
            rec.call_count += 1
            rec.active_calls += 1
            rec.last_run_at = time.strftime("%Y-%m-%dT%H:%M:%S")
        error = ""
        try:
            res = _call_run(rec.run, parameters, player, session_memory)
            if res is None or isinstance(res, str) and not res.strip():
                error = "Nessuna conferma ricevuta."
                return f"{name}: {error}"
            if isinstance(res, str) and res.lower().startswith(("errore ", "errore:", "error ", "error:")):
                error = res[:200]
            return str(res)
        except Exception as e:
            error = str(e) or type(e).__name__
            try:
                from core.security_center import audit_event
                audit_event("plugin_error", name, actor="plugin", status="error", extra={"error": str(e)[:200]})
            except Exception:
                pass
            self._logger(f"Plugin '{name}' crashed during run(): {e}")
            self._notify(f"Plugin '{name}' failed — see the console for details.")
            traceback.print_exc()
            return f"Sir, the '{name}' plugin failed: {e}"

        finally:
            with self._metrics:
                rec.active_calls -= 1
                rec.error_count += int(bool(error))
                rec.last_error = error
                rec.last_duration_ms = round((time.monotonic() - t0) * 1000)

    def set_enabled(self, name: str, enabled: bool) -> bool:
        """Enable or disable a loaded plugin cleanly at runtime."""
        if name not in self._plugins:
            return False
        save_plugin_enabled(name, bool(enabled))
        try:
            from core.security_center import audit_event
            audit_event("plugin_toggled", name, actor="user", extra={"enabled": bool(enabled)})
        except Exception:
            pass
        return True

    def health_check(self, name: str | None = None) -> dict:
        """Return health status for one plugin or the whole registry."""
        enabled = plugin_enabled_snapshot()
        records = [r for r in self._all_records if name is None or r.name == name]
        items = []
        for r in records:
            items.append({
                "name": r.name,
                "file": r.file,
                "status": "builtin" if r.builtin else ("ok" if r.valid and not r.last_error else ("error" if not r.valid else "degraded")),
                "enabled": enabled.get(r.name, True) if r.valid else False,
                "calls": r.call_count,
                "active_calls": r.active_calls,
                "last_duration_ms": r.last_duration_ms,
                "last_run_at": r.last_run_at,
                "errors": r.error_count,
                "last_error": r.last_error or r.error,
                "duplicate_group": r.duplicate_group,
            })
        return {
            "total": len(items),
            "healthy": sum(1 for i in items if i["status"] == "ok"),
            "errors": sum(1 for i in items if i["status"] in ("error", "degraded")),
            "plugins": items,
        }

    # -- called by ui.py's settings tab to render per-plugin config forms --
    def settings_schemas(self) -> list[dict]:
        """One entry per settings SECTION, for enabled plugins that declare a
        PLUGIN_SETTINGS schema. Sections are deduped by namespace so a suite of
        plugins sharing one namespace (e.g. the printer trio) shows a single
        form. Current stored values are merged in so the UI can pre-fill fields.
        """
        enabled = plugin_enabled_snapshot()
        seen: set[str] = set()
        out: list[dict] = []
        for name, rec in self._plugins.items():
            if not rec.settings or not enabled.get(name, True):
                continue
            ns = rec.settings.get("namespace") or rec.name
            if ns in seen:
                continue
            seen.add(ns)
            out.append({
                "plugin":    rec.name,
                "namespace": ns,
                "title":     rec.settings.get("title") or rec.name,
                "fields":    rec.settings.get("fields", []),
                "values":    get_plugin_config(ns),
                "action":    rec.settings.get("action"),   # optional test/connect button
            })
        return out

    # -- called by ui.py's Plugin Manager overlay --
    def list_for_ui(self) -> list[dict]:
        enabled = plugin_enabled_snapshot()
        out = []
        for rec in self._all_records:
            out.append({
                "name": rec.name,
                "description": rec.description,
                "file": rec.file,
                "valid": rec.valid,
                "error": rec.error,
                "builtin": rec.builtin,
                "enabled": enabled.get(rec.name, True) if rec.valid else False,
                "category": rec.category,
                "version": rec.version,
                "permissions": list(rec.permissions),
                "dependencies": list(rec.dependencies),
                "api": rec.api,
                "docs": rec.docs,
                "duplicate_group": rec.duplicate_group,
                "has_settings": bool(rec.settings),
                "call_count": rec.call_count,
                "active_calls": rec.active_calls,
                "error_count": rec.error_count,
                "last_error": rec.last_error,
                "last_run_at": rec.last_run_at,
                "last_duration_ms": rec.last_duration_ms,
            })
        return out


def _call_run(run_fn, parameters, player, session_memory):
    """Invoke run() passing only the kwargs it actually declares (or all of them
    if it has **kwargs), so a minimal `def run(parameters):` plugin still works."""
    sig = inspect.signature(run_fn)
    has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
    kwargs = {}
    if has_var_kw or "player" in sig.parameters:
        kwargs["player"] = player
    if has_var_kw or "session_memory" in sig.parameters:
        kwargs["session_memory"] = session_memory
    return run_fn(parameters, **kwargs)


def _validate(module, filename: str) -> PluginRecord:
    """Returns a PluginRecord; .valid=False + .error set on any problem. Never raises."""
    plugin_meta = getattr(module, "PLUGIN", None)
    if not isinstance(plugin_meta, dict):
        return PluginRecord(name=Path(filename).stem, file=filename,
                             error="Missing PLUGIN dict constant.")

    name = plugin_meta.get("name")
    if not isinstance(name, str) or not _NAME_RE.match(name):
        return PluginRecord(name=str(name or Path(filename).stem), file=filename,
                             error="PLUGIN['name'] missing or not a valid identifier "
                                   "(letters/digits/underscore, must start with letter/underscore).")

    description = plugin_meta.get("description")
    if not isinstance(description, str) or not description.strip():
        return PluginRecord(name=name, file=filename,
                             error="PLUGIN['description'] missing or empty.")

    parameters = plugin_meta.get("parameters", _DEFAULT_PARAMS)
    if not isinstance(parameters, dict) or parameters.get("type") != "OBJECT":
        return PluginRecord(name=name, file=filename,
                             error="PLUGIN['parameters'] must be a dict with \"type\": \"OBJECT\".")

    run_fn = getattr(module, "run", None)
    if not callable(run_fn):
        return PluginRecord(name=name, file=filename,
                             error="Missing callable run(parameters, ...) function.")

    # Optional, self-describing settings schema (rendered by the settings UI).
    # A malformed schema is ignored, never fatal — the plugin still loads.
    settings = getattr(module, "PLUGIN_SETTINGS", None)
    if not (isinstance(settings, dict) and isinstance(settings.get("fields"), list)):
        settings = None

    return PluginRecord(name=name, description=description.strip(), parameters=parameters,
                         run=run_fn, file=filename, valid=True, error="", settings=settings,
                         behavior=_opt_upper(plugin_meta.get("behavior"), _BEHAVIORS),
                         scheduling=_opt_upper(plugin_meta.get("scheduling"), _SCHEDULING),
                         tier=_opt_tier(plugin_meta.get("tier")),
                         brief=_opt_text(plugin_meta.get("brief")),
                         category=str(plugin_meta.get("category") or _infer_category(name, filename, description)).strip(),
                         version=str(plugin_meta.get("version") or "1.0.0").strip(),
                         permissions=list(plugin_meta.get("permissions") or []) if isinstance(plugin_meta.get("permissions"), (list, tuple)) else [],
                         dependencies=list(plugin_meta.get("dependencies") or []) if isinstance(plugin_meta.get("dependencies"), (list, tuple)) else [],
                         api=str(plugin_meta.get("api") or "").strip(),
                         docs=str(plugin_meta.get("docs") or "").strip(),
                         duplicate_group=_DUPLICATE_GROUPS.get(filename, ""))


# The app's own top-level packages. Named explicitly rather than only probed on
# disk, because the case that matters most is the folder being ABSENT: a plugin
# importing core.undo on a build with no core/ at all must still be told to
# update, not to install something called "core".
_FIRST_PARTY = {"core", "memory", "actions", "plugins", "dashboard", "config"}


def _is_first_party(top: str, plugins_dir: Path) -> bool:
    """True when `top` names part of this app rather than a third-party package.

    The disk probe is the second half so a package added to the project later is
    recognised without anyone remembering to edit the set above.
    """
    if top in _FIRST_PARTY:
        return True
    root = plugins_dir.parent
    try:
        return (root / top).is_dir() or (root / f"{top}.py").is_file()
    except OSError:
        return False


# Import name -> the name pip installs it by, where the two differ.
_PIP_NAMES = {
    "cv2": "opencv-python", "PIL": "pillow", "yt_dlp": "yt-dlp", "bs4": "beautifulsoup4",
    "yaml": "pyyaml", "docx": "python-docx", "fitz": "pymupdf", "sklearn": "scikit-learn",
    "serial": "pyserial", "dateutil": "python-dateutil", "googleapiclient": "google-api-python-client",
    "google_auth_oauthlib": "google-auth-oauthlib", "win32api": "pywin32", "win32gui": "pywin32",
    "win32con": "pywin32", "win32clipboard": "pywin32", "pythoncom": "pywin32",
    "paho": "paho-mqtt", "speech_recognition": "SpeechRecognition", "ddgs": "ddgs",
}


def _load_error(path: Path, plugins_dir: Path, exc: Exception) -> str:
    """Turn an import failure into something the person who downloaded the file
    can act on.

    Plugins are shared one file at a time, but some of them sit on a helper —
    anything named with a leading underscore, which this loader deliberately
    skips so it is never treated as a plugin of its own. Download the plugin
    without its helper and Python reports `No module named 'plugins._x'`, which
    is accurate and tells a non-programmer nothing. Naming the missing file, and
    saying it belongs next to this one, turns a support question into a
    thirty-second fix. Nothing here is specific to any plugin: the helper's name
    comes from the exception itself.
    """
    if isinstance(exc, ModuleNotFoundError):
        missing = (getattr(exc, "name", "") or "").split(".")
        if len(missing) == 2 and missing[0] == "plugins" and missing[1].startswith("_"):
            helper = missing[1] + ".py"
            return (f"Needs the shared file '{helper}', which is not in "
                    f"{plugins_dir.name}/. It comes with this plugin — download "
                    f"'{helper}' into the same folder as {path.name} and restart.")
        if missing and missing[0] not in ("plugins",):
            if _is_first_party(missing[0], plugins_dir):
                # 'pip install core' is not merely unhelpful — it is dangerous
                # advice. These names belong to this project, and telling
                # somebody to install a same-named stranger from an index is a
                # supply-chain hazard dressed up as a fix. A plugin written
                # against a newer Mark reaches this line, and the honest answer
                # is that the app is behind the plugin, not that a package is
                # absent.
                needed = "/".join(missing) + ".py"
                return (f"Needs '{needed}', which is part of this app rather than "
                        f"something to install — your copy doesn't have it, so it "
                        f"comes with a newer version. Update the app; there is "
                        f"nothing to pip install.")
            # The name a package is imported by is not always the name it is
            # installed by: "pip install cv2" finds nothing (or a stranger).
            package = _PIP_NAMES.get(missing[0], missing[0])
            return (f"Needs a package that is not installed: "
                    f"pip install {package}")
    return f"Failed to load: {exc}"


def discover_plugins(plugins_dir: Path, core_tool_names: set[str],
                      logger: Callable[[str], None] = print,
                      notify: Callable[[str], None] | None = None) -> PluginRegistry:
    """
    Scans plugins_dir for *.py files (skips files starting with '_', e.g. __init__.py,
    _template.py, and any shared-helper modules an author prefixes with '_').
    Import errors, validation errors, and name collisions are logged and the offending
    file is skipped — they NEVER raise out of this function and never abort the scan
    of remaining files.
    """
    plugins_dir.mkdir(parents=True, exist_ok=True)
    valid: dict[str, PluginRecord] = {}
    all_records: list[PluginRecord] = []

    files = sorted(plugins_dir.glob("*.py"), key=lambda p: p.name)  # deterministic order
    for path in files:
        if path.name.startswith("_"):
            continue
        try:
            module_name = f"plugins.{path.stem}"
            spec = importlib.util.spec_from_file_location(module_name, path)
            if spec is None or spec.loader is None:
                raise ImportError("could not build import spec")
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            try:
                spec.loader.exec_module(module)
            except Exception:
                sys.modules.pop(module_name, None)
                raise

            rec = _validate(module, path.name)

            if rec.valid and rec.name in core_tool_names:
                rec = PluginRecord(name=rec.name, file=path.name, builtin=True,
                                    error=f"'{rec.name}' is built into JARVIS already — "
                                          f"the plugin file is not needed.")
            elif rec.valid and rec.name in valid:
                other = valid[rec.name].file
                rec = PluginRecord(name=rec.name, file=path.name,
                                    error=f"Name '{rec.name}' already used by plugin '{other}' — rejected.")

        except Exception as e:
            rec = PluginRecord(name=path.stem, file=path.name,
                                error=_load_error(path, plugins_dir, e))
            traceback.print_exc()

        all_records.append(rec)
        if rec.valid:
            valid[rec.name] = rec
            logger(f"Plugin loaded: {rec.name} ({path.name})")
        elif rec.builtin:
            logger(f"Plugin skipped: {path.name} — {rec.error}")
        else:
            logger(f"Plugin rejected: {path.name} — {rec.error}")

    notify = notify or (lambda _msg: None)
    registry = PluginRegistry(valid, logger, notify)
    registry._all_records = all_records
    rejected = sum(1 for r in all_records if not r.valid and not r.builtin)
    logger(f"Plugin discovery complete: {len(valid)} active, "
           f"{rejected} rejected, {len(all_records)} total.")
    # The activity log is the user's conversation, not a boot transcript: a
    # plugin that loaded correctly is not news, so only a failure surfaces there
    # — and then as one line, because the per-plugin detail is on the console.
    if rejected:
        notify(f"{rejected} plugin(s) could not be loaded — see the console.")
    return registry
