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
        # Tag characters (U+E0000-U+E007F) are deprecated, render as
        # nothing, and have no legitimate use in a name — they only
        # make an invisible twin of an existing entry ("Acme" vs
        # "Acme<tag>") that lists cannot tell apart.
        if (
            unicodedata.category(ch) == "Cc"
            or ch in _BIDI_CONTROLS
            or 0xE0000 <= ord(ch) <= 0xE007F
        ):
            raise ValueError(f"{field} cannot contain control characters")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field} cannot be empty")
    # A name made only of invisible format characters (zero-width
    # space/joiner, word joiner, BOM, soft hyphen...) renders as a
    # blank row in every list — indistinguishable twins that cannot
    # be told apart or clicked reliably. Require at least one
    # visible character; ZWJ inside emoji/Arabic names stays valid
    # because those names also contain visible characters. The same
    # blank-row trick works with characters whose category looks
    # visible but whose glyph is empty: Braille blank (U+2800, So),
    # Hangul fillers (U+3164/U+FFA0/U+115F/U+1160, Lo), and lone
    # combining marks (Mn/Me — a variation selector or accent with
    # no base letter renders as nothing on its own).
    if not any(_is_visible(ch) for ch in cleaned):
        raise ValueError(f"{field} cannot be empty")
    return cleaned


_BLANK_GLYPHS = frozenset("\u2800\u3164\uffa0\u115f\u1160")
_INVISIBLE_CATEGORIES = frozenset({"Cf", "Cc", "Zl", "Zp", "Zs", "Mn", "Me"})


def _is_visible(ch: str) -> bool:
    return ch not in _BLANK_GLYPHS and unicodedata.category(ch) not in _INVISIBLE_CATEGORIES


def clean_optional_display_name(value: str | None, field: str = "Name") -> str | None:
    """Optional-field variant: None passes through, values are cleaned."""
    if value is None:
        return None
    return clean_display_name(value, field)


def clean_secret_value(value: str | None) -> str | None:
    """Reject secrets containing control characters.

    A provider/MCP secret is sent as an ``Authorization: Bearer``
    header. A pasted value with CR/LF (or other control chars) makes
    httpx raise ``Illegal header value b'Bearer <secret>...'`` —
    echoing the whole secret into task errors, MCP discover results
    and therefore database exports. Real API keys never contain
    control characters, so refuse them at the API boundary.
    """
    if value is None:
        return None
    if any(unicodedata.category(ch) == "Cc" for ch in value):
        raise ValueError("Secret cannot contain control characters")
    return value


def redact_secret(text: str, secret: str | None) -> str:
    """Remove a secret (and its Bearer form) from an error message.

    Defense in depth for secrets stored before validation existed:
    transport errors can embed the Authorization header value.
    """
    if secret and len(secret) >= 4:
        text = text.replace(secret, "[redacted]")
        # httpx renders header values as a bytes repr with escaped
        # control characters, so the raw secret may not match.
        escaped = secret.encode("unicode_escape").decode("ascii")
        if escaped != secret:
            text = text.replace(escaped, "[redacted]")
    if "Illegal header value" in text:
        return "invalid header value (check the stored secret for stray line breaks)"
    return text
