import hashlib
import zipfile
from pathlib import Path

import pytest

from seo_auditor_app import browser, updater

PREFIX = updater.DOWNLOAD_PREFIX


def rel(tag, assets=("seo-auditor-windows.zip", "seo-auditor-macos.zip", "SHA256SUMS.txt"), **kw):
    return {"tag_name": tag, "assets": [{"name": a, "browser_download_url": f"{PREFIX}{tag}/{a}"} for a in assets], **kw}


def test_latest_picks_newest_and_ignores_drafts_and_foreign_tags():
    rels = [rel("app-v0.3.4", draft=True), rel("v9.9.9"), rel("app-v0.3.10"), rel("app-v0.3.9")]
    out = updater.latest("0.3.3", rels, platform="win32")
    assert out["available"] and out["version"] == "0.3.10" and out["url"].endswith("seo-auditor-windows.zip")
    assert updater.latest("0.3.10", rels)["available"] is False
    assert updater.latest("0.3.3", rels, platform="darwin")["url"].endswith("macos.zip")


def test_release_without_checksums_is_not_offered():
    out = updater.latest("0.3.3", [rel("app-v0.3.4", assets=("seo-auditor-windows.zip",))], platform="win32")
    assert out["available"] is False and "motivo" in out


def test_check_survives_network_error():
    def boom(url):
        raise OSError("sin red")
    out = updater.check("0.3.3", fetch=boom)
    assert out["available"] is False and "motivo" in out


def test_parse_sums():
    h = "a" * 64
    assert updater.parse_sums(f"{h}  seo-auditor-windows.zip\n{h} *otro.zip\nbasura\n") == {
        "seo-auditor-windows.zip": h, "otro.zip": h}


class Resp:
    def __init__(self, data: bytes):
        self.content, self.text = data, data.decode("utf-8", "ignore")

    def raise_for_status(self):
        pass

    def iter_content(self, n):
        yield self.content


def _opener(zip_bytes, sums):
    def get(url):
        return Resp(sums.encode() if url.endswith("SHA256SUMS.txt") else zip_bytes)
    return get


def test_download_verifies_hash(tmp_path):
    data = b"zip-contents"
    good = f"{hashlib.sha256(data).hexdigest()}  seo-auditor-windows.zip\n"
    url, sums = f"{PREFIX}app-v1/seo-auditor-windows.zip", f"{PREFIX}app-v1/SHA256SUMS.txt"
    out = updater.download(url, sums, tmp_path / "a.zip", opener=_opener(data, good))
    assert out.read_bytes() == data
    with pytest.raises(ValueError, match="SHA-256"):
        updater.download(url, sums, tmp_path / "b.zip", opener=_opener(b"otra cosa", good))
    assert not (tmp_path / "b.zip").exists()
    with pytest.raises(ValueError, match="no incluye"):
        updater.download(url, sums, tmp_path / "c.zip", opener=_opener(data, "x"))


def test_download_rejects_foreign_urls(tmp_path):
    with pytest.raises(ValueError, match="oficial"):
        updater.download("https://evil.example/a.zip", f"{PREFIX}x/SHA256SUMS.txt", tmp_path / "a.zip")
    with pytest.raises(ValueError, match="oficial"):
        updater.download(f"{PREFIX}x/a.zip", "https://github.com.evil.example/SHA256SUMS.txt", tmp_path / "a.zip")


def test_extract_exe_only_expected_member(tmp_path):
    z = tmp_path / "a.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("seo-auditor.exe", b"MZ")
        f.writestr("../evil.txt", b"x")
    out = updater.extract_exe(z, tmp_path / "w")
    assert out.read_bytes() == b"MZ" and not (tmp_path / "evil.txt").exists()
    z2 = tmp_path / "b.zip"
    with zipfile.ZipFile(z2, "w") as f:
        f.writestr("otro.exe", b"x")
    with pytest.raises(ValueError):
        updater.extract_exe(z2, tmp_path / "w2")


def test_current_target():
    assert updater.current_target(frozen=False) is None
    assert updater.current_target(frozen=True, executable=r"C:\x\seo-auditor.exe", platform="win32") == Path(r"C:\x\seo-auditor.exe")
    assert updater.current_target(frozen=True, executable="/Applications/seo-auditor.app/Contents/MacOS/seo-auditor",
                                  platform="darwin") == Path("/Applications/seo-auditor.app")


def test_prepare_refuses_when_not_installed(tmp_path):
    with pytest.raises(ValueError, match="instalada"):
        updater.prepare(tmp_path, {"url": "", "sums_url": ""})


def test_finish_update_replaces_target_and_records_result(tmp_path, monkeypatch):
    new, old = tmp_path / "nuevo.exe", tmp_path / "viejo.exe"
    new.write_bytes(b"NEW")
    old.write_bytes(b"OLD")
    monkeypatch.setattr(updater.sys, "executable", str(new))
    code = updater.finish_update(str(old), 0, home=tmp_path, wait=5, sleep=lambda s: None, relaunch=False, platform="win32")
    assert code == 0 and old.read_bytes() == b"NEW"
    assert '"ok": true' in (tmp_path / updater.RESULT).read_text()


def test_finish_update_reports_failure(tmp_path, monkeypatch):
    new = tmp_path / "nuevo.exe"
    new.write_bytes(b"NEW")
    monkeypatch.setattr(updater.sys, "executable", str(new))
    target = tmp_path / "no" / "existe" / "viejo.exe"       # carpeta inexistente: no se puede copiar
    code = updater.finish_update(str(target), 0, home=tmp_path, wait=0.2, sleep=lambda s: None, relaunch=False, platform="win32")
    assert code == 1 and '"ok": false' in (tmp_path / updater.RESULT).read_text()


def test_system_browser_detection(tmp_path):
    edge = r"C:\PF\Microsoft\Edge\Application\msedge.exe"
    import os
    env = {"ProgramFiles": r"C:\PF"}
    exists = lambda p: p == os.path.join(r"C:\PF", "Microsoft", "Edge", "Application", "msedge.exe")
    assert browser.system_browser(env=env, platform="win32", exists=exists) == "Microsoft Edge"
    assert browser.system_browser(env=env, platform="win32", exists=lambda p: False) == ""
    assert browser.system_browser(platform="darwin", exists=lambda p: p.endswith("Google Chrome.app")) == "Google Chrome"
    assert browser.available(tmp_path, platform="win32", env=env, exists=lambda p: False) == ""


def test_children_reset_pyinstaller_environment(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(updater.subprocess, "Popen", lambda args, **kw: calls.append(kw))
    updater.launch_replacer(tmp_path / "n.exe", tmp_path / "o.exe", platform="win32")
    assert calls[0]["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
    new = tmp_path / "n.exe"
    new.write_bytes(b"N")
    monkeypatch.setattr(updater.sys, "executable", str(new))
    updater.finish_update(str(tmp_path / "o.exe"), 0, wait=2, sleep=lambda s: None, platform="win32")
    assert calls[1]["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
