"""Unit tests for app/services/normalization.py (Stage 2).

These are pure-function tests: no database, no API, no fixtures required.
"""

from app.services.normalization import (
    normalize_address,
    normalize_company_name,
    normalize_domain,
    normalize_email,
    normalize_phone,
    normalize_tax_id,
)


class TestCompanyNameNormalization:
    def test_strips_and_lowercases(self):
        assert normalize_company_name("  ACME   Industrial  ") == "acme industrial"

    def test_removes_pvt_ltd(self):
        assert normalize_company_name("Acme Industrial Pvt Ltd") == "acme industrial"

    def test_removes_private_limited(self):
        assert normalize_company_name("ACME Industrials Private Limited") == "acme industrials"

    def test_removes_inc_with_punctuation(self):
        assert normalize_company_name("Global-Ventures, Inc.") == "global ventures"

    def test_removes_incorporated(self):
        assert normalize_company_name("TechNova Incorporated") == "technova"

    def test_removes_trailing_period_after_ltd(self):
        assert normalize_company_name("Oceanic Exports Ltd.") == "oceanic exports"

    def test_ampersand_becomes_separator_and_co_suffix_removed(self):
        assert normalize_company_name("Sundar Traders & Co") == "sundar traders"

    def test_hyphen_becomes_space(self):
        assert normalize_company_name("Blue-Ridge Supplies") == "blue ridge supplies"

    def test_none_returns_none(self):
        assert normalize_company_name(None) is None

    def test_blank_returns_none(self):
        assert normalize_company_name("   ") is None

    def test_suffix_only_returns_none(self):
        assert normalize_company_name("Ltd") is None


class TestAddressNormalization:
    def test_lowercases_and_removes_punctuation(self):
        assert (
            normalize_address("No. 12, MG Road, Bangalore - 560001")
            == "no 12 mg road bangalore 560001"
        )

    def test_collapses_whitespace(self):
        assert normalize_address("  22/4    Residency   Road  ") == "22 4 residency road"

    def test_keeps_postal_code(self):
        assert (
            normalize_address("Plot 42, Hitech City Road, Hyderabad 500081")
            == "plot 42 hitech city road hyderabad 500081"
        )

    def test_none_and_blank(self):
        assert normalize_address(None) is None
        assert normalize_address("") is None
        assert normalize_address("   ") is None


class TestPhoneNormalization:
    def test_keeps_country_code_with_plus(self):
        assert normalize_phone("+91 98765 43210") == "+919876543210"

    def test_removes_formatting(self):
        assert normalize_phone("(080) 4123-4567") == "08041234567"

    def test_plain_mobile(self):
        assert normalize_phone("98450 12345") == "9845012345"

    def test_takes_first_when_multiple_numbers(self):
        assert normalize_phone("98200 12345 / 98200 99999") == "9820012345"

    def test_no_digits_returns_none(self):
        assert normalize_phone("call centre") is None

    def test_none_and_blank(self):
        assert normalize_phone(None) is None
        assert normalize_phone("") is None


class TestTaxIdNormalization:
    def test_uppercases_and_removes_spaces(self):
        assert normalize_tax_id("29 abcde 1234f 1z5") == "29ABCDE1234F1Z5"

    def test_removes_hyphens(self):
        assert normalize_tax_id("29-AABC-S1234K1Z2") == "29AABCS1234K1Z2"

    def test_already_clean_value_unchanged(self):
        assert normalize_tax_id("36AADCT1234M1Z8") == "36AADCT1234M1Z8"

    def test_none_and_blank(self):
        assert normalize_tax_id(None) is None
        assert normalize_tax_id("   ") is None


class TestEmailNormalization:
    def test_lowercases_and_strips(self):
        assert normalize_email("  Sales@Acme-Industrial.COM ") == "sales@acme-industrial.com"

    def test_without_at_returns_none(self):
        assert normalize_email("not-an-email") is None

    def test_inner_whitespace_returns_none(self):
        assert normalize_email("sales @acme.com") is None

    def test_none_and_blank(self):
        assert normalize_email(None) is None
        assert normalize_email("") is None


class TestDomainNormalization:
    def test_extracts_domain_from_url_with_path(self):
        assert normalize_domain("https://www.acme-industrial.com/about") == "acme-industrial.com"

    def test_strips_query_string(self):
        assert normalize_domain("https://acme.com?utm_source=newsletter") == "acme.com"

    def test_strips_www_and_uppercase(self):
        assert normalize_domain("WWW.MetroHardware.CO.IN") == "metrohardware.co.in"

    def test_strips_port(self):
        assert normalize_domain("acme.com:8080") == "acme.com"

    def test_bare_domain_unchanged(self):
        assert normalize_domain("  oceanic.co  ") == "oceanic.co"

    def test_no_dot_returns_none(self):
        assert normalize_domain("localhost") is None

    def test_scheme_only_returns_none(self):
        assert normalize_domain("http://") is None

    def test_none_and_blank(self):
        assert normalize_domain(None) is None
        assert normalize_domain("") is None


class TestRound1NarrativePair:
    """The Round 1 pitch example: two spellings of the same Acme customer."""

    def test_acme_pair_normalizes_to_different_but_comparable_names(self):
        first = normalize_company_name("Acme Industrial Pvt Ltd")
        second = normalize_company_name("ACME Industrials Private Limited")
        assert first == "acme industrial"
        assert second == "acme industrials"
        assert first != second  # close, but not equal -> Stage 3 decides via scoring
