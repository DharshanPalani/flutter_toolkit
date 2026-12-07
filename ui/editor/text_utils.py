"""Pure text helpers used by the code editor.

Keeping these free of Qt widgets makes the indentation and bracket logic easy to
unit test and reuse by future editing modes (for example the layout designer).
"""

import re

BRACKET_PAIRS = {"(": ")", "[": "]", "{": "}"}
CLOSING_BRACKETS = frozenset(BRACKET_PAIRS.values())
OPENING_BRACKETS = frozenset(BRACKET_PAIRS)
ALL_BRACKETS = OPENING_BRACKETS | CLOSING_BRACKETS

_IDENTIFIER_CHAR = re.compile(r"[A-Za-z0-9_$]")
_OPEN_XML_ELEMENT = re.compile(r"<[A-Za-z_][^>]*>$")

_CLOSING_FOR_OPENING = BRACKET_PAIRS
_OPENING_FOR_CLOSING = {closing: opening for opening, closing in BRACKET_PAIRS.items()}


def is_identifier_char(character: str) -> bool:
    """Return True when the character can be part of a code identifier."""
    return bool(character) and bool(_IDENTIFIER_CHAR.fullmatch(character))


def matching_bracket_position(text: str, position: int) -> int | None:
    """Return the offset of the bracket that matches ``text[position]``.

    Brackets inside strings and comments are not special-cased: this is a
    best-effort helper for visual bracket matching, not a parser.
    """
    if position < 0 or position >= len(text):
        return None

    character = text[position]
    if character in _CLOSING_FOR_OPENING:
        opener = character
        closer = _CLOSING_FOR_OPENING[character]
        step = 1
    elif character in _OPENING_FOR_CLOSING:
        opener = _OPENING_FOR_CLOSING[character]
        closer = character
        step = -1
    else:
        return None

    depth = 0
    index = position
    while 0 <= index < len(text):
        character = text[index]
        if character == opener:
            depth += step
        elif character == closer:
            depth -= step
        if depth == 0 and index != position:
            return index
        index += step
    return None


def leading_whitespace(text: str) -> str:
    """Return the whitespace prefix of a line."""
    return text[: len(text) - len(text.lstrip())]


def indent_width_of(text: str) -> int:
    """Return the visual indentation width of a line (tabs count as 4)."""
    return len(leading_whitespace(text).replace("\t", "    "))


def opens_block(line_prefix: str) -> bool:
    """Return True when the trimmed prefix ends by opening a block."""
    content = line_prefix.strip()
    if not content:
        return False
    if content[-1] in OPENING_BRACKETS:
        return True
    # An XML start tag such as <LinearLayout ...> opens a nested element.
    return bool(_OPEN_XML_ELEMENT.search(content)) and not content.endswith("</")


def indent_for_new_line(line_prefix: str, indent_width: int) -> str:
    """Return the indentation for a new line inserted after ``line_prefix``."""
    base = indent_width_of(line_prefix)
    extra = indent_width if opens_block(line_prefix) else 0
    return " " * (base + extra)


def next_indent_column(column: int, indent_width: int) -> int:
    """Return the next indentation stop at or after ``column``."""
    if indent_width <= 0:
        return column
    remainder = column % indent_width
    return column + (indent_width - remainder if remainder else indent_width)


def previous_indent_column(column: int, indent_width: int) -> int:
    """Return the previous indentation stop before ``column``."""
    if indent_width <= 0:
        return column
    remainder = column % indent_width
    return max(0, column - (remainder or indent_width))


def indent_text_line(text: str, indent_width: int) -> str:
    """Add one indentation level to a single line."""
    return " " * indent_width + text


def unindent_text_line(text: str, indent_width: int) -> str:
    """Remove up to one indentation level from a single line."""
    count = min(len(leading_whitespace(text)), indent_width)
    return text[count:]
