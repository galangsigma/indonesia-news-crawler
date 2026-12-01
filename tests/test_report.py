import json
from datetime import datetime, timedelta, timezone

import pytest

from idnews.cli import main
from idnews.report import Topic, build_report, load_articles, match_article, render_markdown

NOW = datetime(2026, 12, 2, 12, tzinfo=timezone.utc)
WINDOW = (datetime(2026, 11, 29, tzinfo=timezone.utc), NOW)


def art(source, title, text, published, url=None):
    return {
        "url": url or f"https://{source}.example/{abs(hash((title, published)))}",
        "source": source, "outlet": source.upper(), "category": "ekonomi",
        "title": title, "text": text, "published": published,
    }


ARTICLES = [
    art("kontan", "OJK cabut izin usaha BPR", "Otoritas Jasa Keuangan (OJK) mencabut izin...",
        "2026-12-02T03:00:00+00:00"),
    art("detik", "Rupiah melemah sore ini", "Menurut Otoritas Jasa Keuangan, kondisi stabil.",
        "2026-12-01T20:00:00+00:00"),
    art("kompas", "Harga cabai naik", "Tidak ada kaitannya dengan pengawasan bank.",
        "2026-12-01T10:00:00+00:00"),
    # Substring of a longer word must not count as a mention.
    art("antara", "Kabar BOJKA", "Perusahaan BOJKA meluncurkan produk.", "2026-12-01T09:00:00+00:00"),
]

OJK = Topic.parse("OJK=OJK|Otoritas Jasa Keuangan")


def test_topic_parse():
    assert Topic.parse("OJK") == Topic("OJK", ("OJK",))
    assert OJK.terms == ("OJK", "Otoritas Jasa Keuangan")
    with pytest.raises(ValueError):
        Topic.parse("=")


def test_match_is_whole_word_and_case_insensitive():
    assert match_article(ARTICLES[0], OJK)["in_title"] is True
    assert match_article(ARTICLES[1], OJK)["in_title"] is False
    assert match_article(ARTICLES[2], OJK) is None
    assert match_article(ARTICLES[3], OJK) is None
    assert match_article(art("x", "ojk", "", "2026-12-01T00:00:00+00:00"), OJK)


def test_build_report_aggregates():
    r = build_report(ARTICLES, OJK)
    assert r["matches"] == 2 and r["in_title"] == 1
    assert r["outlets_covering"] == 2 and r["outlets_scanned"] == 4
    assert r["first_reported"]["outlet"] == "DETIK"
    # 2026-12-01T20:00Z is 2 Dec in WIB, so both land on the same day.
    assert r["by_day"] == [("2026-12-02", 2)]
    assert [m["outlet"] for m in r["articles"]] == ["KONTAN", "DETIK"]
    assert "Otoritas Jasa Keuangan" in r["articles"][1]["snippet"]


def test_render_markdown_compares_topics():
    reports = [build_report(ARTICLES, OJK), build_report(ARTICLES, Topic.parse("Bank Indonesia"))]
    md = render_markdown(reports, WINDOW)
    assert "## Comparison" in md
    assert "| OJK | 2 | 1 | 2/4 |" in md
    assert "No articles matched" in md


def test_load_articles_filters_window_dedups_and_skips_bad_lines(tmp_path):
    lines = [json.dumps(a) for a in ARTICLES]
    lines.append(lines[0])                       # duplicate
    lines.append('{"url": "https://cut-off')     # truncated by an interrupted run
    lines.append(json.dumps(art("old", "Lama", "OJK", "2026-11-01T00:00:00+00:00")))
    (tmp_path / "articles-2026-12-02.jsonl").write_text("\n".join(lines), encoding="utf-8")
    loaded = load_articles(tmp_path, *WINDOW)
    assert len(loaded) == 4


def test_cli_report_writes_markdown_and_json(tmp_path, capsys):
    data = tmp_path / "data"
    data.mkdir()
    recent = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    (data / "articles-x.jsonl").write_text(
        json.dumps(art("kontan", "OJK awasi pinjol", "Isi berita OJK.", recent)), encoding="utf-8")
    out = tmp_path / "r.md"
    main(["report", "--topic", "OJK", "--data-dir", str(data), "--output", str(out)])
    assert "OJK: 1 articles, 1/1 outlets" in capsys.readouterr().out
    assert "OJK awasi pinjol" in out.read_text(encoding="utf-8")
    assert json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))["topics"][0]["matches"] == 1


def test_no_snippets_leaves_excerpts_out(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    recent = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    (data / "articles-x.jsonl").write_text(
        json.dumps(art("kontan", "OJK awasi pinjol", "Isi rahasia berita OJK.", recent)), encoding="utf-8")
    out = tmp_path / "r.md"
    main(["report", "--topic", "OJK", "--data-dir", str(data), "--output", str(out), "--no-snippets"])
    assert "Isi rahasia" not in out.read_text(encoding="utf-8")
    assert "Isi rahasia" not in out.with_suffix(".json").read_text(encoding="utf-8")
