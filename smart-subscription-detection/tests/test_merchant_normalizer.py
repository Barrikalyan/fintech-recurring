"""Tests for MerchantNormalizer."""

from services.merchant_normalizer import MerchantNormalizer, clean_merchant_text


def test_netflix_variants_grouped():
    normalizer = MerchantNormalizer()
    variants = [
        "NETFLIX.COM",
        "Netflix India",
        "NETFLIX PAYMENT",
        "UPI/NETFLIX.COM AUTOPAY",
        "NETFLX INDIA",
    ]
    results = normalizer.normalize_batch(variants)
    assert all(r.normalized_name == "NETFLIX" for r in results)
    assert all(r.is_known_merchant is True for r in results)
    assert all(r.category == "Streaming" for r in results)
    assert [r.original_description for r in results] == variants


def test_spotify_variants_grouped():
    normalizer = MerchantNormalizer()
    variants = [
        "SPOTIFY",
        "Spotify Premium",
        "SPOTIFY INDIA",
        "UPI/SPOTIFY MUSIC",
        "SPOTFY PREMIUM",
    ]
    results = normalizer.normalize_batch(variants)
    assert all(r.normalized_name == "SPOTIFY" for r in results)
    assert all(r.is_known_merchant is True for r in results)
    assert all(r.category == "Music" for r in results)


def test_unknown_merchants_not_forced_into_known_brands():
    normalizer = MerchantNormalizer()
    unknowns = [
        "SHARMA KIRANA STORE",
        "FITBOX MEAL PREP",
        "LOCAL PUBLIC LIBRARY",  # must not falsely match "LIC"
        "CONTACT SOLUTIONS PVT LTD",  # must not falsely match "ACT"
        "ENJOY BAKERY",  # must not falsely match "JIO"
    ]
    results = normalizer.normalize_batch(unknowns)
    for res in results:
        assert res.is_known_merchant is False
        assert res.category == "Unknown"


def test_distinct_numbered_unknown_outlets_stay_separate():
    normalizer = MerchantNormalizer()
    results = normalizer.normalize_batch(["CAFE AROMA 1", "CAFE AROMA 2"])
    assert results[0].normalized_name != results[1].normalized_name


def test_clean_merchant_text_strips_noise_and_preserves_brand():
    assert clean_merchant_text("UPI/NETFLIX.COM - 987654") == "NETFLIX"
    assert clean_merchant_text("  spotify!!   india  ") == "SPOTIFY INDIA"
    assert clean_merchant_text("RAZORPAY*CHATGPT PLUS", remove_filler=True) == "CHATGPT PLUS"
