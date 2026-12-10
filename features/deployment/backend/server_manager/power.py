"""Cross-platform system keep-awake manager for active deployment builds.

Keeps the host awake while builds, pipelines, or queued deployments run and
automatically releases the sleep assertion once all active work completes.
Built 100% on the Python standard library.
"""

from __future__ import annotations

import atexit
import ctypes
import logging
import shutil
import subprocess
import sys
import threading
import time
from typing import Any, Optional

_POWER_LOCK = threading.Lock()
_ENABLED: bool = False
_AUTO_OFF: bool = True
_SAW_ACTIVE_WORK: bool = False
_STARTED_AT: Optional[float] = None
_LAST_AUTO_OFF_AT: Optional[float] = None
_LAST_REASON: str = ""
_PROCESS: Optional[subprocess.Popen] = None
_WIN_STOP_EVENT: Optional[threading.Event] = None
_WIN_THREAD: Optional[threading.Thread] = None

# Windows SetThreadExecutionState flags
_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001


def _detect_platform_inhibitor() -> dict[str, Any]:
    """Inspect OS capabilities for preventing system idle sleep."""
    plat = sys.platform
    if plat == "darwin":
        exe = shutil.which("caffeinate")
        return {
            "supported": bool(exe),
            "platform": plat,
            "method": "caffeinate" if exe else "none",
            "executable": exe,
            "note": (
                "Prevents macOS idle & AC sleep while lid is open (or clamshell with AC + display)."
                if exe
                else "macOS 'caffeinate' binary not found in PATH."
            ),
        }
    if plat.startswith("linux"):
        exe = shutil.which("systemd-inhibit")
        return {
            "supported": bool(exe),
            "platform": plat,
            "method": "systemd-inhibit" if exe else "none",
            "executable": exe,
            "note": (
                "Inhibits idle and sleep via systemd-logind while builds run."
                if exe
                else "'systemd-inhibit' not found; cannot inhibit sleep on this host."
            ),
        }
    if plat == "win32":
        has_win = hasattr(ctypes, "windll") and hasattr(ctypes.windll, "kernel32")
        return {
            "supported": has_win,
            "platform": plat,
            "method": "SetThreadExecutionState" if has_win else "none",
            "executable": None,
            "note": (
                "Prevents Windows idle system sleep via kernel32 SetThreadExecutionState."
                if has_win
                else "Windows kernel32 API unavailable."
            ),
        }
    return {
        "supported": False,
        "platform": plat,
        "method": "none",
        "executable": None,
        "note": f"System sleep inhibition is not supported on platform '{plat}'.",
    }


def _get_active_work_counts() -> dict[str, int]:
    """Count running jobs, active pipelines, and non-paused queue items."""
    running_jobs = 0
    running_pipelines = 0
    queue_running = 0
    queue_pending = 0

    try:
        import jobs
        with jobs._JOBS_LOCK:
            active_in_jobs = sum(
                1
                for j in jobs._JOBS.values()
                if isinstance(j, dict) and j.get("status") in ("running", "chaining", "stopping")
            )
            active_locks = len(jobs._APP_LOCKS)
            running_jobs = max(active_in_jobs, active_locks)
    except Exception:
        pass

    try:
        from pipelines import engine as pipe_engine
        with pipe_engine._PIPELINES_LOCK:
            running_pipelines = sum(
                1
                for r in pipe_engine._PIPELINE_RUNS.values()
                if isinstance(r, dict) and r.get("status") == "running"
            )
    except Exception:
        pass

    try:
        from deploy_queue import engine as q_engine
        with q_engine._QUEUE_LOCK:
            if q_engine._QUEUE_INITIALIZED:
                is_paused = bool(q_engine._IS_PAUSED)
                for it in q_engine._QUEUE_ITEMS:
                    if not isinstance(it, dict):
                        continue
                    st = it.get("status")
                    if st == "running":
                        queue_running += 1
                    elif st == "pending" and not is_paused:
                        queue_pending += 1
    except Exception:
        pass

    total_active = running_jobs + running_pipelines + queue_running + queue_pending
    return {
        "runningJobs": running_jobs,
        "runningPipelines": running_pipelines,
        "queueRunning": queue_running,
        "queuePending": queue_pending,
        "totalActive": total_active,
    }


def _is_inhibitor_running_locked() -> bool:
    if _PROCESS is not None and _PROCESS.poll() is None:
        return True
    if _WIN_THREAD is not None and _WIN_THREAD.is_alive():
        return True
    return False


def _start_windows_keeper_locked() -> tuple[bool, Optional[str]]:
    global _WIN_STOP_EVENT, _WIN_THREAD
    stop_evt = threading.Event()
    ready_evt = threading.Event()
    err_box: list[str] = []

    def _keeper() -> None:
        try:
            res = ctypes.windll.kernel32.SetThreadExecutionState(
                _ES_CONTINUOUS | _ES_SYSTEM_REQUIRED
            )
            if res == 0:
                err_box.append("SetThreadExecutionState returned 0")
                ready_evt.set()
                return
            ready_evt.set()
            stop_evt.wait()
        except Exception as exc:
            err_box.append(str(exc))
            ready_evt.set()
        finally:
            try:
                ctypes.windll.kernel32.SetThreadExecutionState(_ES_CONTINUOUS)
            except Exception:
                pass

    t = threading.Thread(target=_keeper, name="keep-awake-win", daemon=True)
    t.start()
    ready_evt.wait(timeout=2.0)
    if err_box:
        stop_evt.set()
        return False, err_box[0]
    _WIN_STOP_EVENT = stop_evt
    _WIN_THREAD = t
    return True, None


def _start_inhibitor_locked(cap: dict[str, Any]) -> tuple[bool, Optional[str]]:
    global _PROCESS
    if _is_inhibitor_running_locked():
        return True, None

    plat = cap["platform"]
    exe = cap.get("executable")

    if plat == "darwin" and exe:
        try:
            _PROCESS = subprocess.Popen(
                [exe, "-i", "-s"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True, None
        except Exception as exc:
            logging.warning("Failed to start caffeinate: %s", exc)
            return False, str(exc)

    if plat.startswith("linux") and exe:
        try:
            _PROCESS = subprocess.Popen(
                [
                    exe,
                    "--what=idle:sleep",
                    "--who=Dev Deployment Console",
                    "--why=Keeping system awake while builds run",
                    "--mode=block",
                    sys.executable,
                    "-c",
                    "import time; time.sleep(2592000)",
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True, None
        except Exception as exc:
            logging.warning("Failed to start systemd-inhibit: %s", exc)
            return False, str(exc)

    if plat == "win32" and cap["supported"]:
        return _start_windows_keeper_locked()

    return False, cap.get("note") or "Sleep inhibitor unsupported"


def _stop_inhibitor_locked() -> None:
    global _PROCESS, _WIN_STOP_EVENT, _WIN_THREAD
    proc = _PROCESS
    _PROCESS = None
    if proc is not None:
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=1.5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=1.0)
        except Exception as exc:
            logging.warning("Failed to terminate keep-awake process: %s", exc)

    if _WIN_STOP_EVENT is not None:
        try:
            _WIN_STOP_EVENT.set()
        except Exception:
            pass
        _WIN_STOP_EVENT = None
    _WIN_THREAD = None


def _reconcile_auto_off_locked(counts: dict[str, int], work_started: bool = False) -> None:
    global _ENABLED, _SAW_ACTIVE_WORK, _STARTED_AT, _LAST_AUTO_OFF_AT, _LAST_REASON
    if not _ENABLED:
        return

    # If the child inhibitor exited unexpectedly, reflect that cleanly.
    if not _is_inhibitor_running_locked():
        _ENABLED = False
        _SAW_ACTIVE_WORK = False
        _STARTED_AT = None
        _LAST_REASON = "process_exited"
        return

    has_work = counts["totalActive"] > 0
    if work_started or has_work:
        _SAW_ACTIVE_WORK = True

    if _AUTO_OFF and _SAW_ACTIVE_WORK and not has_work:
        _stop_inhibitor_locked()
        _ENABLED = False
        _SAW_ACTIVE_WORK = False
        _STARTED_AT = None
        _LAST_AUTO_OFF_AT = time.time()
        _LAST_REASON = "auto_off_builds_finished"
        logging.info("All active builds finished; Keep Awake auto-toggled off.")


def _build_status_payload_locked(cap: dict[str, Any], counts: dict[str, int]) -> dict[str, Any]:
    active = _ENABLED and _is_inhibitor_running_locked()
    return {
        "success": True,
        "enabled": _ENABLED,
        "active": active,
        "autoOff": _AUTO_OFF,
        "sawActiveWork": _SAW_ACTIVE_WORK,
        "hasActiveWork": counts["totalActive"] > 0,
        "workCounts": counts,
        "startedAt": _STARTED_AT,
        "elapsedSeconds": int(time.time() - _STARTED_AT) if (_ENABLED and _STARTED_AT) else 0,
        "lastAutoOffAt": _LAST_AUTO_OFF_AT,
        "lastReason": _LAST_REASON,
        "supported": cap["supported"],
        "platform": cap["platform"],
        "method": cap["method"],
        "note": cap["note"],
    }


def get_keep_awake_status() -> dict[str, Any]:
    """Return current system keep-awake state and active build counts."""
    cap = _detect_platform_inhibitor()
    counts = _get_active_work_counts()
    with _POWER_LOCK:
        _reconcile_auto_off_locked(counts)
        return _build_status_payload_locked(cap, counts)


def set_keep_awake(enabled: bool, auto_off: Optional[bool] = None) -> dict[str, Any]:
    """Enable or disable system keep-awake mode."""
    global _ENABLED, _AUTO_OFF, _SAW_ACTIVE_WORK, _STARTED_AT, _LAST_REASON
    cap = _detect_platform_inhibitor()
    counts = _get_active_work_counts()

    with _POWER_LOCK:
        if enabled:
            if not cap["supported"]:
                payload = _build_status_payload_locked(cap, counts)
                payload["success"] = False
                payload["error"] = cap["note"]
                return payload

            if auto_off is not None:
                _AUTO_OFF = bool(auto_off)
            elif not _ENABLED:
                _AUTO_OFF = True

            ok, err = _start_inhibitor_locked(cap)
            if not ok:
                _ENABLED = False
                _SAW_ACTIVE_WORK = False
                _STARTED_AT = None
                payload = _build_status_payload_locked(cap, counts)
                payload["success"] = False
                payload["error"] = err or "Failed to activate keep-awake inhibitor"
                return payload

            _ENABLED = True
            _STARTED_AT = _STARTED_AT or time.time()
            if counts["totalActive"] > 0:
                _SAW_ACTIVE_WORK = True
            _LAST_REASON = "manual"
        else:
            _stop_inhibitor_locked()
            _ENABLED = False
            _SAW_ACTIVE_WORK = False
            _STARTED_AT = None
            if auto_off is not None:
                _AUTO_OFF = bool(auto_off)
            _LAST_REASON = "manual"

        return _build_status_payload_locked(cap, counts)


def sync_keep_awake(work_started: bool = False) -> dict[str, Any]:
    """Reconcile keep-awake state when a job, pipeline, or queue item changes state."""
    with _POWER_LOCK:
        if not _ENABLED:
            return {"success": True, "enabled": False, "active": False}
    cap = _detect_platform_inhibitor()
    counts = _get_active_work_counts()
    with _POWER_LOCK:
        _reconcile_auto_off_locked(counts, work_started=work_started)
        return _build_status_payload_locked(cap, counts)


def shutdown_keep_awake() -> None:
    """Release any active OS sleep inhibitor on server shutdown."""
    global _ENABLED, _SAW_ACTIVE_WORK, _STARTED_AT, _LAST_REASON
    with _POWER_LOCK:
        _stop_inhibitor_locked()
        _ENABLED = False
        _SAW_ACTIVE_WORK = False
        _STARTED_AT = None
        _LAST_REASON = "server_shutdown"


atexit.register(shutdown_keep_awake)
