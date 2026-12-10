"""
Reversible, LaTeX-safe PII masking before cloud LLM transmission.

Replaces private candidate contact strings (phone number, email address, and
optional street address) with pure alphanumeric uppercase tokens that contain
zero LaTeX-special characters (`_`, `[`, `]`, `{`, `}`, `$`, `#`, `&`, `%`),
so LLMs preserve them verbatim across Stage 1 blueprints and Stage 2 LaTeX.
Original values are restored locally before `pdflatex` compilation or MongoDB
persistence.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Mapping
from typing import Any

PHONE_PLACEHOLDER = "CANDIDATEPHONETOKEN"
PHONE_COMPACT_PLACEHOLDER = "CANDIDATEPHONECOMPACTTOKEN"
EMAIL_PLACEHOLDER = "CANDIDATEEMAILTOKEN"
ADDRESS_PLACEHOLDER = "CANDIDATEADDRESSTOKEN"

_COMPACT_PHONE_STRIP_RE = re.compile(r"[\s().-]+")
_MIN_PHONE_DIGITS = 7


def _normalize_compact_phone(phone: str) -> str:
    """Return a whitespace/punctuation-stripped phone form for `tel:` URIs."""
    return _COMPACT_PHONE_STRIP_RE.sub("", phone.strip())


def _has_enough_digits(value: str) -> bool:
    return sum(ch.isdigit() for ch in value) >= _MIN_PHONE_DIGITS


class PIIShield:
    """
    Reversible token-replacement shield for candidate PII sent to external LLMs.

    Usage:
        shield = PIIShield.from_professional_data(sanitized_data)
        masked_data = shield.mask_data(sanitized_data)
        ...
        restored_latex = shield.restore_text(generated_latex)
    """

    def __init__(self, placeholder_to_value: Mapping[str, str] | None = None) -> None:
        cleaned: dict[str, str] = {}
        if placeholder_to_value:
            for token, raw_value in placeholder_to_value.items():
                token_str = str(token).strip()
                value_str = str(raw_value).strip()
                if token_str and value_str:
                    cleaned[token_str] = value_str
        self._placeholder_to_value: dict[str, str] = cleaned

    @classmethod
    def from_professional_data(
        cls,
        professional_data: Mapping[str, Any] | None,
        *,
        mask_phone: bool = True,
        mask_email: bool = True,
        mask_address: bool = True,
        extra_secrets: Mapping[str, str] | None = None,
    ) -> PIIShield:
        """Build a shield from a MongoDB `professionals` document."""
        mapping: dict[str, str] = {}
        contact = (
            professional_data.get("contact")
            if isinstance(professional_data, Mapping)
            else None
        )
        if isinstance(contact, Mapping):
            raw_phone = contact.get("phone")
            if mask_phone and isinstance(raw_phone, str) and raw_phone.strip():
                phone = raw_phone.strip()
                mapping[PHONE_PLACEHOLDER] = phone
                compact = _normalize_compact_phone(phone)
                if compact and compact != phone and _has_enough_digits(compact):
                    mapping[PHONE_COMPACT_PLACEHOLDER] = compact

            raw_email = contact.get("email")
            if mask_email and isinstance(raw_email, str) and raw_email.strip():
                mapping[EMAIL_PLACEHOLDER] = raw_email.strip()

            raw_address = contact.get("address")
            if mask_address and isinstance(raw_address, str) and raw_address.strip():
                mapping[ADDRESS_PLACEHOLDER] = raw_address.strip()

        if extra_secrets:
            for token, value in extra_secrets.items():
                if token.strip() and value.strip():
                    mapping[token.strip()] = value.strip()

        return cls(mapping)

    @property
    def has_replacements(self) -> bool:
        """Return True when at least one PII value is registered for masking."""
        return bool(self._placeholder_to_value)

    @property
    def placeholders(self) -> tuple[str, ...]:
        """Return the active placeholder tokens registered in this shield."""
        return tuple(self._placeholder_to_value.keys())

    def mask_text(self, text: str) -> str:
        """Replace all registered sensitive strings inside `text` with safe tokens."""
        if not text or not self._placeholder_to_value:
            return text

        masked = text
        # Sort longest original values first so formatted strings take precedence
        # over shorter substrings (e.g. formatted phone vs. compact phone).
        ordered_pairs = sorted(
            self._placeholder_to_value.items(),
            key=lambda item: len(item[1]),
            reverse=True,
        )
        for token, original in ordered_pairs:
            masked = masked.replace(original, token)
        return masked

    def restore_text(self, text: str) -> str:
        """Restore all placeholder tokens inside `text` back to original values."""
        if not text or not self._placeholder_to_value:
            return text

        restored = text
        # Sort longest tokens first to avoid partial prefix overlap.
        ordered_pairs = sorted(
            self._placeholder_to_value.items(),
            key=lambda item: len(item[0]),
            reverse=True,
        )
        for token, original in ordered_pairs:
            restored = restored.replace(token, original)
        return restored

    def mask_data(self, data: dict[str, Any]) -> dict[str, Any]:
        """
        Return a deep copy of `data` with all registered PII values masked.

        The original `data` dictionary is never mutated.
        """
        cloned: dict[str, Any] = copy.deepcopy(data)
        if not self._placeholder_to_value:
            return cloned
        return self._mask_recursive(cloned)

    def _mask_recursive(self, node: Any) -> Any:
        if isinstance(node, str):
            return self.mask_text(node)
        if isinstance(node, dict):
            return {key: self._mask_recursive(val) for key, val in node.items()}
        if isinstance(node, list):
            return [self._mask_recursive(item) for item in node]
        return node
