import csv

from seo_auditor.models import Issue
from seo_auditor.platform import limit_for, load_platforms
from seo_auditor.report import write_local
from seo_auditor.rules import load_rules

URL = "https://sites.google.com/view/x/home"


def test_google_sites_limits():
    platforms, rules = load_platforms(), load_rules()
    limits = platforms["google_sites"]["limits"]
    assert set(limits) <= set(rules)
    for rule in ("ONP-003", "TECH-015", "TECH-016", "TECH-018", "WHT-002"):
        assert limit_for(platforms, "google_sites", rule)
    for rule in ("ONP-004", "ONP-007", "ONP-008", "ONP-015"):
        assert not limit_for(platforms, "google_sites", rule)


def test_issues_csv_says_what_cannot_be_fixed(tmp_path):
    from test_units import _result
    result = _result()
    result.platform = "google_sites"
    issues = [Issue("ONP-003", "low", "onpage", URL, "sin meta description"),
              Issue("ONP-004", "medium", "onpage", URL, "sin H1")]
    paths = write_local(tmp_path, result, issues, "R", platforms=load_platforms())
    rows = {r["rule_id"]: r["arreglable_en_plataforma"]
            for r in csv.DictReader(paths["issues"].open(encoding="utf-8-sig"))}
    assert rows["ONP-003"].startswith("limitado en Google Sites") and rows["ONP-004"] == ""


def test_thin_content_is_not_charged_twice():
    from test_quality import _page, _run
    frame = "https://www.gstatic.com/atari/embeds/abc/embed.html#sites-embed"
    ids = {r for r, _ in _run([_page("", main_word_count=15, visible_iframes=[frame])])}
    assert "ONP-007" in ids and "ONP-013" not in ids
    ids = {r for r, _ in _run([_page("", main_word_count=15)])}
    assert "ONP-013" in ids
