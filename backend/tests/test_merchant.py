import pytest

from app.utils.merchant import normalize_merchant


@pytest.mark.parametrize(
    ("raw_description", "expected"),
    [
        ("NETFLIX.COM*MUM", "Netflix"),
        ("NFLX SUBSCRIPTION", "Netflix"),
        ("AMZN PRIME INDIA", "Amazon Prime"),
        ("Prime Video Membership", "Amazon Prime"),
        ("UPI/DR/412345678901/NETFLIX COM/HDFC/netflix@ybl", "Netflix"),
        ("ACH D- SPOTIFY INDIA-1234567", "Spotify"),
        ("NACH/LIC OF INDIA PREMIUM/8841", "LIC"),
        ("4532XXXXXXXX1234 DROPBOX*BILLING", "Dropbox"),
        ("UPI/DR/987654321012/SWIGGY/ICICI/swiggy@okicici", "Swiggy"),
    ],
)
def test_normalize_merchant_known_aliases(raw_description: str, expected: str) -> None:
    assert normalize_merchant(raw_description) == expected


def test_normalize_merchant_fuzzy_and_fallback_and_empty() -> None:
    # Typo close to canonical name (>= 90 RapidFuzz threshold)
    assert normalize_merchant("NETFLX") == "Netflix"
    # Unknown merchant returns cleaned Title Case
    assert normalize_merchant("UPI/DR/1122334455/BLUE TOKAI COFFEE/HDFC/bt@ybl") == "Blue Tokai Coffee"
    # Pure noise returns None
    assert normalize_merchant("UPI/DR/1234567890/HDFC") is None
    assert normalize_merchant("   ") is None
