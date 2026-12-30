"""Grade monitor: detects new/changed grades on the Study Results page.

Transport is the pure-HTTP ``siakang`` library (siakang-scrapling): no
browser. ``fetch()`` maps ``SiakangClient.get_grades()`` onto the persisted
payload shape the change-detection loop has always used, so existing
``FILE_DATA`` baselines and notification formats stay compatible.
"""

import json
import os
import sys
import time
import traceback
from pathlib import Path

from siakang import SiakangAuthError, SiakangClient, SiakangError

from ..config import URL_TARGET
from ..logging_setup import log
from .base import BaseMonitor


def _fmt_score(value):
    """Format a numeric score the way the portal page did ('95', '79.5')."""
    if value is None:
        return "---"
    return str(int(value)) if float(value).is_integer() else str(value)


def _fmt_ip(value):
    """Format IP/IPK the way the portal page did ('3.91'), or '-' if unset."""
    if value is None:
        return "-"
    return f"{float(value):.2f}"


class GradeMonitor(BaseMonitor):
    """Monitors study results for grade and GPA changes via SiakangClient."""

    label = "NILAI"

    def __init__(self, config, notifier, session=None, client_factory=None):
        # ponytail: session=None -> BaseMonitor leaves a lazy factory instead of
        # launching a browser; grades never need one (pure HTTP via SiakangClient).
        # Only KrsMonitor passes a real session to activate/select semesters.
        super().__init__(config, notifier, session=session)
        self._client_factory = client_factory or SiakangClient
        self._client = None
        self._session_file = self._derive_session_file()
        self._profile_name = None

    def _derive_session_file(self):
        """Per-task cookie file next to FILE_DATA, so workers skip re-login."""
        file_data = getattr(self.config, "file_data", None)
        if not file_data:
            return None
        path = Path(file_data)
        return str(path.with_name(f".siakang_session_{path.stem}.json"))

    # -- client lifecycle ---------------------------------------------------

    def _open_client(self):
        if self._session_file:
            Path(self._session_file).parent.mkdir(parents=True, exist_ok=True)
        self._client = self._client_factory(
            email=self.config.login_id,
            password=self.config.password,
            session_file=self._session_file,
        )
        return self._client.__enter__()

    def _close_client(self):
        if self._client is not None:
            try:
                self._client.__exit__(None, None, None)
            except Exception:
                pass
            self._client = None

    def ensure_client(self):
        if self._client is None:
            log("[INFO] Trying to login to Siakang...")
            self._open_client()
            log("[SUCCESS] Login successful.")
        return self._client

    def close(self):
        self._close_client()
        super().close()

    # -- semester resolution --------------------------------------------------

    def _resolve_semester(self):
        """Resolve the configured semester code to a display title."""
        code = getattr(self.config, "target_semester_code", None)
        semesters = []
        try:
            semesters = [
                {
                    "title": s["name"],
                    "code": s["code"],
                    "url": f"https://siakang.untirta.ac.id/dashboard/change-semester/{s['id']}",
                }
                for s in self.ensure_client().list_semesters()
            ]
        except Exception as e:
            log(f"[WARNING] Failed to fetch semester list: {e}")
        self.semesters = semesters

        if code:
            for sem in semesters:
                if sem["code"] == code:
                    self.selected_semester_title = sem["title"]
                    self.selected_semester_url = sem["url"]
                    log(f"[SUCCESS] Selected Semester: {sem['title']}")
                    return
            log(f"[ERROR] Semester with code '{code}' not found. Using default.")
        else:
            log("[INFO] Using current active semester (no changes).")

    def run(self):
        """Open the HTTP client, resolve the semester, then enter the loop."""
        run_once = "--run-once" in sys.argv
        log(f"[INFO] Siakang Academic Monitoring ({self.label}) Started... "
            f"{'(Run Once Mode)' if run_once else ''}")
        try:
            self.ensure_client()
        except SiakangAuthError as e:
            log(f"[ERROR] Login failed: {e}")
            log("[ERROR] Initial login failed. Stopping script.")
            return
        except SiakangError as e:
            log(f"[ERROR] Login failed: {e}")
            log("[ERROR] Initial login failed. Stopping script.")
            return

        self._resolve_semester()
        self.loop(run_once)

    # -- fetching -------------------------------------------------------------

    def _student_name(self):
        """Profile name via SiakangClient.get_biodata(); cached on success only."""
        if self._profile_name is None:
            try:
                biodata = self.ensure_client().get_biodata(tab_keys=["biodata"])
                self._profile_name = (biodata.get("biodata") or {}).get("nama") or "-"
            except Exception as e:
                log(f"[WARNING] Failed to fetch biodata name: {e}")
                return "-"
        return self._profile_name

    def fetch(self):
        """Fetch grade data via SiakangClient.get_grades(), mapped to the
        persisted shape {nama, nim, ips, ipk, total_sks, nilai: [...]}."""
        try:
            result = self.ensure_client().get_grades(
                semester=getattr(self.config, "target_semester_code", None) or None
            )
        except SiakangAuthError:
            log("[WARNING] Session expired. Re-login and retrying once...")
            self._close_client()
            try:
                result = self.ensure_client().get_grades(
                    semester=getattr(self.config, "target_semester_code", None) or None
                )
            except Exception as e:
                log(f"[ERROR] Failed to fetch grades after re-login: {e}")
                return None
        except SiakangError as e:
            log(f"[ERROR] Failed to fetch grades: {e}")
            return None
        except Exception as e:
            log(f"[ERROR] Critical error in get_data: {e}")
            return None

        courses = []
        total_sks = 0
        for c in result.get("courses", []):
            credits = c.get("credits") or 0
            total_sks += credits
            name = c.get("name", "")
            code = c.get("code", "")
            courses.append({
                "matkul": f"{name} ({code})" if code else name,
                "sks": credits,
                "nilai": _fmt_score(c.get("score")),
                "mutu": c.get("letter") or "---",
            })

        return {
            "nama": self._student_name(),
            "nim": self.config.login_id,
            "ips": _fmt_ip(result.get("ip")),
            "ipk": _fmt_ip(result.get("ipk")),
            "total_sks": total_sks,
            "nilai": courses,
        }

    def _grade_message(self, cur, with_grades=True):
        """Build a grade notification. If with_grades=False, omit scores."""
        semester_info = f"🎓 *{self.selected_semester_title}*\n\n" if self.selected_semester_title else ""
        if not with_grades:
            return (f"🔔 *NILAI KELUAR!*\n"
                    f"{semester_info}"
                    f"\U0001F4DA *Matkul:* {cur['matkul']}\n\n"
                    f"Cek di: [Siakang Untirta]({URL_TARGET})")
        return (f"🔔 *NILAI KELUAR!*\n"
                f"{semester_info}"
                f"\U0001F4DA *Matkul:* {cur['matkul']}\n"
                f"\U0001F4CA *Nilai:* `{cur['nilai']}`\n"
                f"✨ *Mutu:* `{cur['mutu']}`\n\n"
                f"Cek di: [Siakang Untirta]({URL_TARGET})")

    def loop(self, run_once):
        c = self.config

        if not self.semesters:
            log("[WARNING] Cannot find semester list. Using system default.")

        while True:
            old_data = None
            try:
                current_data = self.fetch()
                next_check = time.strftime('%H:%M:%S', time.localtime(time.time() + c.interval))

                if not current_data:
                    log(f"[WARNING] Data is empty or failed to fetch. Will retry at: {next_check}")
                else:
                    # Run change detection whenever we have data. If no baseline
                    # file exists yet (first run / after reset), old_data stays
                    # None -> old_courses empty -> the branch below notifies every
                    # grade that is already out (empty -> grades appearing).
                    if os.path.exists(c.file_data):
                        try:
                            with open(c.file_data, "r") as f:
                                old_data = json.load(f)
                        except Exception:
                            old_data = None

                    old_courses = []
                    if isinstance(old_data, list):
                        old_courses = old_data
                    elif isinstance(old_data, dict):
                        old_courses = old_data.get('nilai', [])

                    current_courses = current_data.get('nilai', [])

                    changes = []

                    if old_courses:
                        for cur, old in zip(current_courses, old_courses):
                            if old['nilai'] != cur['nilai']:
                                changes.append(cur)

                        if isinstance(old_data, dict):
                            if old_data.get('ips') != current_data.get('ips') and current_data.get('ips') != "-":
                                changes.append(f"\U0001F4C8 *IPS Berubah*: {old_data.get('ips')} -> {current_data.get('ips')}")
                            if old_data.get('ipk') != current_data.get('ipk') and current_data.get('ipk') != "-":
                                changes.append(f"\U0001F4C8 *IPK Berubah*: {old_data.get('ipk')} -> {current_data.get('ipk')}")
                    else:
                        for cur in current_courses:
                            if cur['nilai'] and cur['nilai'] != "---":
                                changes.append(cur)

                    if old_courses and len(current_courses) > len(old_courses):
                        for cur in current_courses[len(old_courses):]:
                            if cur['nilai'] and cur['nilai'] != "---":
                                changes.append(cur)

                    if changes:
                        for change in changes:
                            if isinstance(change, dict):
                                tg_msg = self._grade_message(change, not self.config.notify_without_grades_telegram)
                                wa_msg = self._grade_message(change, not self.config.notify_without_grades_whatsapp)
                                self.notifier.send_per_channel(tg_msg, wa_msg)
                            else:
                                tg_msg = change if not self.config.notify_without_grades_telegram else None
                                wa_msg = change if not self.config.notify_without_grades_whatsapp else None
                                self.notifier.send_per_channel(tg_msg, wa_msg)
                        log(f"[SUCCESS] Detected {len(changes)} grade changes! (Check again: {next_check})")
                    else:
                        log(f"[STATUS] No changes. (Last: {time.strftime('%H:%M:%S')} | Next: {next_check})")

                if current_data:
                    current_courses = current_data.get('nilai', [])
                    is_complete = all(d['nilai'] != "---" for d in current_courses)

                    was_complete = False
                    if old_data:
                        old_c = old_data if isinstance(old_data, list) else old_data.get('nilai', [])
                        was_complete = all(d['nilai'] != "---" for d in old_c)

                    if is_complete and not was_complete and len(current_courses) > 0:
                        semester_info = f"\U0001F393 *{self.selected_semester_title}*\n\n" if self.selected_semester_title else ""
                        msg_complete = (f"\U0001F389 *SEMUA NILAI SUDAH KELUAR!*\n"
                                        f"{semester_info}"
                                        f"\U0001F464 *{current_data.get('nama')}*\n"
                                        f"\U0001F4C8 *IPS:* {current_data.get('ips')} | *IPK:* {current_data.get('ipk')}\n"
                                        f"Silakan cek portal Siakang untuk detail lengkap.\n"
                                        f"[Login Siakang]({URL_TARGET})")
                        tg_msg = msg_complete if not self.config.notify_without_grades_telegram else None
                        wa_msg = msg_complete if not self.config.notify_without_grades_whatsapp else None
                        self.notifier.send_per_channel(tg_msg, wa_msg)
                        log("[SUCCESS] All grades released notification sent!")

                if current_data:
                    with open(c.file_data, "w") as f:
                        json.dump(current_data, f, indent=4)

            except Exception as e:
                log(f"[ERROR] Error in monitor loop: {e}")
                traceback.print_exc()

            if run_once:
                log("[SUCCESS] Completed (Run Once Mode).")
                break

            time.sleep(c.interval)
