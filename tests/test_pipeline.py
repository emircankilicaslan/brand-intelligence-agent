from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))


# ---------------------------------------------------------------------------
# Config tests
# ---------------------------------------------------------------------------

def test_brand_config_from_dict():
    from agent.config import BrandConfig

    config = BrandConfig(brand_name="Test Brand", website_url="https://example.com")
    assert config.brand_name == "Test Brand"
    assert config.min_resolution == 512
    assert config.max_images == 150


def test_brand_config_from_file(tmp_path):
    import json
    from agent.config import BrandConfig

    cfg = {
        "brand_name": "Test Brand",
        "website_url": "https://example.com",
        "crawl_depth": 1,
        "max_images": 50,
        "min_resolution": 256,
        "output_dir": str(tmp_path),
    }
    p = tmp_path / "brand.json"
    p.write_text(json.dumps(cfg))
    loaded = BrandConfig.from_file(str(p))
    assert loaded.brand_name == "Test Brand"
    assert loaded.crawl_depth == 1
    assert loaded.max_images == 50


# ---------------------------------------------------------------------------
# Deduplication tests
# ---------------------------------------------------------------------------

def test_deduplicate_removes_exact_copies(tmp_path):
    from PIL import Image as PILImage
    from agent.models import ImageRecord
    from processors.deduplicator import deduplicate

    img = PILImage.new("RGB", (600, 600), color=(120, 60, 30))

    p1 = tmp_path / "img1.jpg"
    p2 = tmp_path / "img2.jpg"
    img.save(str(p1))
    img.save(str(p2))

    r1 = ImageRecord(url="http://a.com/1.jpg", local_path=str(p1), width=600, height=600, source_page_url="")
    r2 = ImageRecord(url="http://a.com/2.jpg", local_path=str(p2), width=600, height=600, source_page_url="")

    result = deduplicate([r1, r2])
    assert len(result) == 1


def test_deduplicate_keeps_different_images(tmp_path):
    import random
    from PIL import Image as PILImage
    from agent.models import ImageRecord
    from processors.deduplicator import deduplicate

    rng = random.Random(1)

    def make_noise_image(seed: int) -> PILImage.Image:
        rng2 = random.Random(seed)
        data = bytes(rng2.randint(0, 255) for _ in range(600 * 600 * 3))
        return PILImage.frombytes("RGB", (600, 600), data)

    img1 = make_noise_image(42)
    img2 = make_noise_image(9999)

    p1 = tmp_path / "img1.jpg"
    p2 = tmp_path / "img2.jpg"
    img1.save(str(p1))
    img2.save(str(p2))

    r1 = ImageRecord(url="http://a.com/1.jpg", local_path=str(p1), width=600, height=600, source_page_url="")
    r2 = ImageRecord(url="http://a.com/2.jpg", local_path=str(p2), width=600, height=600, source_page_url="")

    result = deduplicate([r1, r2])
    assert len(result) == 2


def test_deduplicate_handles_empty():
    from processors.deduplicator import deduplicate
    result = deduplicate([])
    assert result == []


# ---------------------------------------------------------------------------
# Color extractor tests
# ---------------------------------------------------------------------------

def test_extract_palette_returns_swatches(tmp_path):
    from PIL import Image as PILImage
    from processors.color_extractor import extract_palette

    colors_rgb = [(200, 30, 30), (30, 30, 200), (30, 200, 30), (200, 200, 30), (30, 200, 200)]
    paths = []
    for i, c in enumerate(colors_rgb):
        img = PILImage.new("RGB", (600, 600), color=c)
        p = tmp_path / f"color_{i}.jpg"
        img.save(str(p))
        paths.append(str(p))

    swatches = extract_palette(paths, n_colors=3)
    assert len(swatches) > 0
    assert all(hasattr(s, "hex") for s in swatches)
    assert all(0.0 <= s.frequency <= 1.0 for s in swatches)


def test_extract_palette_empty_input():
    from processors.color_extractor import extract_palette
    result = extract_palette([])
    assert result == []


# ---------------------------------------------------------------------------
# Website crawler tests
# ---------------------------------------------------------------------------

def test_classify_page_types():
    from collectors.website_crawler import _classify_page

    assert _classify_page("https://brand.com/about-us") == "about"
    assert _classify_page("https://brand.com/shop/dress") == "product"
    assert _classify_page("https://brand.com/journal/post-1") == "blog"
    assert _classify_page("https://brand.com/lookbook/ss24") == "lookbook"
    assert _classify_page("https://brand.com/faq") == "faq"
    assert _classify_page("https://brand.com/random-page") == "general"


def test_same_domain_check():
    from collectors.website_crawler import _is_same_domain

    assert _is_same_domain("https://www.brand.com", "https://brand.com/shop") is True
    assert _is_same_domain("https://brand.com", "https://otherbrand.com") is False
    assert _is_same_domain("https://brand.com", "https://cdn.brand.com/img.jpg") is False


def test_image_url_extraction():
    from collectors.website_crawler import WebsiteCrawler
    from agent.config import BrandConfig

    config = BrandConfig(brand_name="Test", website_url="https://example.com")
    crawler = WebsiteCrawler(config)

    html = """
    <html><body>
    <img src="/product/dress.jpg" alt="Red dress" />
    <img data-src="https://cdn.example.com/img2.jpg" alt="Coat" />
    <img src="logo.png" alt="logo" />
    </body></html>
    """
    metas = list(crawler.extract_image_urls(html, "https://example.com/shop"))
    urls = [m["url"] for m in metas]
    assert any("dress" in u for u in urls)
    assert any("img2" in u for u in urls)


# ---------------------------------------------------------------------------
# PDF generation smoke test
# ---------------------------------------------------------------------------

def test_pdf_generation_smoke(tmp_path):
    from agent.models import BrandDNA, ColorSwatch, VisualCluster
    from synthesizers.pdf_generator import generate_pdf

    dna = BrandDNA(
        brand_name="Smoke Test Brand",
        website_url="https://smoketest.com",
        run_id="test-001",
        brand_voice="Minimal and considered.",
        recurring_vocabulary=["effortless", "understated", "craft"],
        stated_values=["Sustainability", "Quality"],
        positioning_statement="Quiet luxury for the discerning few.",
        audience_demographics="Urban professionals, 28-45.",
        audience_psychographics="Values craft and longevity over trend.",
        silhouette_notes="Relaxed, unstructured silhouettes.",
        styling_cues="Tonal dressing with occasional texture contrast.",
        color_palette=[
            ColorSwatch(hex="#1A1A1A", rgb=(26, 26, 26), frequency=0.35, name="black"),
            ColorSwatch(hex="#F5F0EB", rgb=(245, 240, 235), frequency=0.28, name="off-white"),
        ],
        garment_categories={"coat": 12, "dress": 8, "trouser": 6},
        visual_clusters=[
            VisualCluster(
                cluster_id=0,
                label="Visual Group 1",
                description="Clean product shots on neutral backgrounds.",
                representative_images=[],
                size=25,
            )
        ],
        total_images_collected=80,
        total_images_after_filter=74,
        pages_crawled=22,
    )

    out = str(tmp_path / "smoke_test.pdf")
    result = generate_pdf(dna, out)
    assert Path(result).exists()
    assert Path(result).stat().st_size > 5000


def test_pdf_turkish_characters_are_embedded_in_font(tmp_path):
    """ı, ş, ğ gibi harfler için Unicode destekli font seçilmeli (Helvetica siyah kare çizer)."""
    from agent.models import BrandDNA
    from synthesizers import pdf_generator

    if pdf_generator.FONT_REGULAR == "Helvetica":
        import pytest
        pytest.skip("Sistemde Unicode destekli font yok")

    dna = BrandDNA(
        brand_name="Işıklı Çiçek",
        website_url="https://ornek.example",
        run_id="tr-001",
        brand_voice="Şık, sade ve özenli.",
    )
    out = pdf_generator.generate_pdf(dna, str(tmp_path / "tr.pdf"))
    assert Path(out).stat().st_size > 5000


def test_dna_toplanan_ve_suzulen_gorsel_sayilari_ayri_tutulur(tmp_path, monkeypatch):
    """İndirilen görsel sayısı, süzgeçten geçenden farklıysa rapor ikisini de doğru göstermeli."""
    import asyncio

    from agent import orchestrator
    from agent.config import BrandConfig
    from agent.models import BrandTextCorpus, ImageRecord

    def kayit(i):
        return ImageRecord(url=f"https://x/{i}.jpg", local_path=str(tmp_path / f"{i}.jpg"), width=800, height=800, source_page_url="https://x/")

    class SahteIndirici:
        def __init__(self, *a, **k):
            pass

        async def download_batch(self, metas):
            return [kayit(i) for i in range(10)]

    class SahteSiniflandirici:
        def classify_batch(self, records):
            return records[:6]

    monkeypatch.setattr(orchestrator, "ImageDownloader", SahteIndirici)
    monkeypatch.setattr(orchestrator, "deduplicate", lambda r: r[:8])
    monkeypatch.setattr(orchestrator, "FashionClassifier", SahteSiniflandirici)
    monkeypatch.setattr(orchestrator, "extract_palette", lambda paths: [])
    monkeypatch.setattr(orchestrator, "analyze_brand_voice", lambda corpus, name: {})
    monkeypatch.setattr(orchestrator, "synthesize_visual_identity", lambda *a, **k: {})
    monkeypatch.setattr(orchestrator, "describe_visual_clusters", lambda *a, **k: [])

    config = BrandConfig(brand_name="Test", website_url="https://example.com", output_dir=str(tmp_path))
    agent = orchestrator.BrandIntelligenceAgent(config)
    records = asyncio.run(agent._download_and_filter([{"url": "u"}]))
    dna = agent._build_dna(records, BrandTextCorpus(), [])

    assert len(records) == 6
    assert dna.total_images_collected == 10
    assert dna.total_images_after_filter == 6


def test_pdf_markup_like_text_does_not_crash(tmp_path):
    """Siteden veya LLM'den gelen '<' ve '&' içeren metin PDF üretimini düşürmemeli."""
    from agent.models import BrandDNA
    from synthesizers.pdf_generator import generate_pdf

    dna = BrandDNA(
        brand_name="A<B & Co",
        website_url="https://example.com/?a=1&b=<2>",
        run_id="markup-001",
        generated_at="2024-01-01T00:00:00",
        brand_voice="Sizes <XL, <b>bold and <br> ease",
        recurring_vocabulary=["<XL", "H&M"],
        stated_values=["<care>"],
        positioning_statement="Fit <S",
    )
    assert Path(generate_pdf(dna, str(tmp_path / "x.pdf"))).stat().st_size > 0
