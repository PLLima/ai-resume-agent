"""
Unit tests for the reversible, LaTeX-safe PII Shield.
"""

import copy
import unittest
from typing import Any

from src.utils.pii_shield import (
    ADDRESS_PLACEHOLDER,
    EMAIL_PLACEHOLDER,
    PHONE_COMPACT_PLACEHOLDER,
    PHONE_PLACEHOLDER,
    PIIShield,
)


class TestPIIShield(unittest.TestCase):
    """Verify reversible masking and restoration of private candidate contact fields."""

    def setUp(self) -> None:
        self.sample_professional: dict[str, Any] = {
            "fullName": "Pedro Lubaszewski Lima",
            "location": {"en": "Paris Area, France"},
            "contact": {
                "phone": "+33 6 12 34 56 78",
                "email": "contact@pllima.com",
                "address": "12 Rue de la Paix, Paris",
                "website": "https://pllima.com",
                "github": "https://github.com/PLLima",
            },
            "summary": {
                "en": "Reach me at +33 6 12 34 56 78 or contact@pllima.com.",
            },
        }

    def test_placeholders_contain_no_latex_special_characters(self) -> None:
        """Verify all placeholders are pure uppercase ASCII safe for LaTeX."""
        for token in (
            PHONE_PLACEHOLDER,
            PHONE_COMPACT_PLACEHOLDER,
            EMAIL_PLACEHOLDER,
            ADDRESS_PLACEHOLDER,
        ):
            self.assertTrue(token.isalpha() and token.isupper())

    def test_mask_data_hides_pii_without_mutating_input(self) -> None:
        """Verify mask_data replaces PII fields without mutating the source dict."""
        original_snapshot = copy.deepcopy(self.sample_professional)
        shield = PIIShield.from_professional_data(self.sample_professional)

        self.assertTrue(shield.has_replacements)
        masked = shield.mask_data(self.sample_professional)

        # Original payload remains untouched.
        self.assertEqual(self.sample_professional, original_snapshot)

        # Sensitive contact values are replaced with LaTeX-safe tokens.
        self.assertEqual(masked["contact"]["phone"], PHONE_PLACEHOLDER)
        self.assertEqual(masked["contact"]["email"], EMAIL_PLACEHOLDER)
        self.assertEqual(masked["contact"]["address"], ADDRESS_PLACEHOLDER)
        # Non-sensitive public channels remain intact.
        self.assertEqual(masked["contact"]["website"], "https://pllima.com")
        self.assertEqual(masked["contact"]["github"], "https://github.com/PLLima")
        # Duplicate occurrences elsewhere in the payload are also masked.
        self.assertNotIn("+33 6 12 34 56 78", masked["summary"]["en"])
        self.assertNotIn("contact@pllima.com", masked["summary"]["en"])
        self.assertIn(PHONE_PLACEHOLDER, masked["summary"]["en"])
        self.assertIn(EMAIL_PLACEHOLDER, masked["summary"]["en"])

    def test_round_trip_latex_href_and_compact_tel_uri(self) -> None:
        """Verify mailto and compacted tel: href links round-trip identically."""
        shield = PIIShield.from_professional_data(self.sample_professional)
        latex = (
            r"\href{mailto:contact@pllima.com}{contact@pllima.com} $|$ "
            r"\href{tel:+33612345678}{+33 6 12 34 56 78}"
        )

        masked = shield.mask_text(latex)
        self.assertNotIn("contact@pllima.com", masked)
        self.assertNotIn("+33612345678", masked)
        self.assertNotIn("+33 6 12 34 56 78", masked)
        self.assertIn(EMAIL_PLACEHOLDER, masked)
        self.assertIn(PHONE_COMPACT_PLACEHOLDER, masked)
        self.assertIn(PHONE_PLACEHOLDER, masked)

        restored = shield.restore_text(masked)
        self.assertEqual(restored, latex)

    def test_generalist_sanitized_record_without_phone_still_shields_email(
        self,
    ) -> None:
        """Verify records with phone stripped still register and restore email."""
        sanitized = copy.deepcopy(self.sample_professional)
        sanitized["contact"].pop("phone")
        sanitized["contact"].pop("address")

        shield = PIIShield.from_professional_data(sanitized)
        self.assertTrue(shield.has_replacements)
        self.assertEqual(shield.placeholders, (EMAIL_PLACEHOLDER,))

        masked = shield.mask_data(sanitized)
        self.assertEqual(masked["contact"]["email"], EMAIL_PLACEHOLDER)
        self.assertEqual(
            shield.restore_text(f"\\href{{mailto:{EMAIL_PLACEHOLDER}}}{{email}}"),
            r"\href{mailto:contact@pllima.com}{email}",
        )

    def test_empty_or_missing_contact_produces_noop_shield(self) -> None:
        """Verify missing contact section produces an inactive no-op shield."""
        shield = PIIShield.from_professional_data({"fullName": "Jane Doe"})
        self.assertFalse(shield.has_replacements)
        self.assertEqual(shield.mask_text("plain text"), "plain text")
        self.assertEqual(shield.restore_text("plain text"), "plain text")
        self.assertEqual(shield.mask_data({"a": "b"}), {"a": "b"})

    def test_extra_secrets_and_selective_flags(self) -> None:
        """Verify selective masking flags and custom extra secrets round-trip."""
        shield = PIIShield.from_professional_data(
            self.sample_professional,
            mask_phone=True,
            mask_email=False,
            mask_address=False,
            extra_secrets={"CUSTOMTOKEN": "SECRET-123"},
        )
        masked = shield.mask_text(
            "Phone +33 6 12 34 56 78, Email contact@pllima.com, Code SECRET-123"
        )
        self.assertIn(PHONE_PLACEHOLDER, masked)
        self.assertIn("contact@pllima.com", masked)
        self.assertIn("CUSTOMTOKEN", masked)
        self.assertNotIn("SECRET-123", masked)
        self.assertEqual(
            shield.restore_text(masked),
            "Phone +33 6 12 34 56 78, Email contact@pllima.com, Code SECRET-123",
        )


if __name__ == "__main__":
    unittest.main()
