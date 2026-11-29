import plistlib
import subprocess
from pathlib import Path

import pytest

from seo_auditor_app import browser, scheduler


class Rec:
    def __init__(self, stdout="", rc=0):
        self.calls, self.stdout, self.rc = [], stdout, rc

    def __call__(self, args, **kw):
        self.calls.append((args, kw))
        return subprocess.CompletedProcess(args, self.rc, self.stdout, "")


def test_validation():
    for d, h in ((7, 9), (-1, 9), (0, 24), ("1", 9)):
        with pytest.raises(scheduler.ScheduleError):
            scheduler.install(Path("/x"), d, h, platform="win32", runner=Rec())


def test_windows_task_quotes_paths_with_spaces():
    r = Rec()
    msg = scheduler.install(Path(r"C:\Users\Gio Pérez\SEO Auditor"), 0, 9, platform="win32", runner=r)
    args = r.calls[0][0]
    assert args[:3] == ["schtasks", "/Create", "/TN"] and "MON" in args and "09:00" in args
    tr = args[args.index("/TR") + 1]
    assert '"--run-scheduled"' in tr and r"SEO Auditor" in tr and tr.count('"') % 2 == 0
    assert msg == "Cada lunes a las 09:00"


def test_macos_plist_weekday_and_replace(tmp_path):
    r = Rec()
    scheduler.install(tmp_path / "home", 0, 7, platform="darwin", runner=r, user_home=tmp_path)
    plist = plistlib.loads((tmp_path / "Library/LaunchAgents/com.seoauditor.semanal.plist").read_bytes())
    assert plist["StartCalendarInterval"] == {"Weekday": 1, "Hour": 7, "Minute": 0}        # lunes = 1 en launchd
    assert "--run-scheduled" in plist["ProgramArguments"]
    assert [c[0][1] for c in r.calls] == ["bootout", "bootstrap"]
    scheduler.remove(platform="darwin", runner=r, user_home=tmp_path)
    assert not (tmp_path / "Library/LaunchAgents/com.seoauditor.semanal.plist").exists()


def test_cron_replaces_only_its_own_line_and_quotes():
    existing = "30 2 * * * backup.sh\n0 5 * * 3 old '--run-scheduled' # seo-auditor-semanal\n"
    r = Rec(stdout=existing)
    scheduler.install(Path("/home/g'io/SEO"), 6, 22, platform="linux", runner=r)
    written = [c for c in r.calls if c[0] == ["crontab", "-"]][0][1]["input"]
    assert "backup.sh" in written and written.count("seo-auditor-semanal") == 1
    assert "0 22 * * 0 " in written and "'\\''" in written       # domingo = 0 en cron, comilla escapada


def test_notify_passes_text_through_env_not_command():
    r = Rec()
    evil = "x'; Remove-Item -Recurse C:\\ #"
    assert scheduler.notify("t", evil, platform="win32", runner=r)
    args, kw = r.calls[0]
    assert evil not in " ".join(args) and kw["env"]["SEO_TEXT"] == evil[:240]


def test_browser_install_reports_failure_and_success(tmp_path, monkeypatch):
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", "0")
    ok, msg = browser.install(tmp_path, runner=Rec(rc=1))
    assert not ok and not browser.installed(tmp_path)
    (browser.folder(tmp_path) / "chromium-1234").mkdir(parents=True)
    assert browser.installed(tmp_path)
    assert browser.install(tmp_path, runner=Rec(rc=0))[0] is True
