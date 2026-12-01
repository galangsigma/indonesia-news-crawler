import pytest

from idnews.extract import category_from_url


@pytest.mark.parametrize("url, expected", [
    ("https://www.cnnindonesia.com/nasional/20261201163403-12-1433746/blokir-akses", "nasional"),
    ("https://bola.okezone.com/read/2026/12/01/261/3257250/sudah-juara-grup", "bola"),
    ("https://katadata.co.id/berita/industri/6b0ee4e80df67/menhub-targetkan", "industri"),
    ("https://news.detik.com/berita/d-8779040/pdip-soal-metode", "news"),
    ("https://www.suara.com/news/2026/12/01/234046/saksi-bongkar", "news"),
    ("https://keuangan.kontan.co.id/news/adira-finance-sebut", "keuangan"),
    ("https://www.antaranews.com/berita/5892267/terpuruk-di-zona-degradasi", None),
])
def test_category_from_url(url, expected):
    assert category_from_url(url) == expected
