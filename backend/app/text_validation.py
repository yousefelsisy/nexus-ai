"""Shared validation for single-line display names.

Names are rendered in lists, exports and notifications. Control
characters (including NUL) and bidirectional-override characters have
no legitimate use in a name and enable spoofed-looking entries
(e.g. an RTL override making "Safe\\u202etxt.exe" display reversed),
so they are rejected at the API boundary. Ordinary Unicode —
Arabic, emoji ZWJ sequences, combining marks — stays allowed.
"""

import unicodedata

# Bidi embedding/override/isolate controls and directional marks.
_BIDI_CONTROLS = frozenset(
    chr(c)
    for c in (
        0x200E, 0x200F,  # LRM, RLM
        0x202A, 0x202B, 0x202C, 0x202D, 0x202E,  # embeddings + overrides
        0x2066, 0x2067, 0x2068, 0x2069,  # isolates
    )
)


def clean_display_name(value: str, field: str = "Name") -> str:
    """Strip a display name, rejecting empty/control-char values."""
    for ch in value:
        if unicodedata.category(ch) == "Cc" or ch in _BIDI_CONTROLS:
            raise ValueError(f"{field} cannot contain control characters")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field} cannot be empty")
    # A name made only of invisible format characters (zero-width
    # space/joiner, word joiner, BOM, soft hyphen...) renders as a
    # blank row in every list — indistinguishable twins that cannot
    # be told apart or clicked reliably. Require at least one
    # visible character; ZWJ inside emoji/Arabic names stays valid
    # because those names also contain visible characters.
    if not any(unicodedata.category(ch) not in ("Cf", "Cc", "Zl", "Zp", "Zs") for ch in cleaned):
        raise ValueError(f"{field} cannot be empty")
    return cleaned


def clean_optional_display_name(value: str | None, field: str = "Name") -> str | None:
    """Optional-field variant: None passes through, values are cleaned."""
    if value is None:
        return None
    return clean_display_name(value, field)
