"""
Cleans malformed JSON returned by an LLM before json.loads(), ported from the
base project's json_cleaner.py unchanged in behaviour.

safe_json_loads(raw, context):
    1. clean: strip code fences, replace known bad characters (lookalike rupee
       signs, smart quotes, dashes, zero-width spaces), NFKC, control chars,
       trailing commas, bare NaN/Infinity
    2. json.loads
    3. truncation recovery (_try_extract_json) for responses cut off at
       max_output_tokens
    4. raise JSONDecodeError with the problem area in the message
"""

import json
import logging
import re
import unicodedata

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Character replacement map — covers all known problematic characters seen
# in Indian invoice PDFs / Gemini OCR output.
# ---------------------------------------------------------------------------
_CHAR_REPLACEMENTS = {
    # Malformed / lookalike Rupee symbols
    "\u012b": "Rs",  # ī  (a lookalike seen in Indian invoice PDFs)
    "\u20b9": "Rs",  # ₹  (standard rupee — safe to keep as-is or replace)
    "\u0930": "Rs",  # र  (Devanagari Ra)
    "\u00a4": "Rs",  # ¤  (generic currency sign)
    # Smart / curly quotes → straight
    "\u2018": "'",  # '
    "\u2019": "'",  # '
    "\u201c": '"',  # "
    "\u201d": '"',  # "
    "\u201a": "'",  # single low-9 quote
    "\u201e": '"',  # „
    # Dashes → hyphen
    "\u2013": "-",  # en-dash
    "\u2014": "-",  # —  em-dash
    "\u2012": "-",  # figure dash
    # Whitespace variants → regular space
    "\u00a0": " ",  # non-breaking space
    "\u200b": "",  # zero-width space
    "\u200c": "",  # zero-width non-joiner
    "\u200d": "",  # zero-width joiner
    "\ufeff": "",  # BOM
    # Ellipsis
    "\u2026": "...",
    # Bullet / middle dot
    "\u2022": "-",
    "\u00b7": ".",
}


def _replace_known_chars(text: str) -> str:
    """Replace known problematic characters using the map above."""
    for bad, good in _CHAR_REPLACEMENTS.items():
        text = text.replace(bad, good)
    return text


def _normalize_unicode(text: str) -> str:
    """NFKC normalisation — collapses compatibility variants."""
    return unicodedata.normalize("NFKC", text)


def _strip_control_chars(text: str) -> str:
    """Remove ASCII control characters except tab, newline, carriage-return."""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)


def _strip_json_fences(text: str) -> str:
    """Remove ```json ... ``` or ``` ... ``` wrappers Gemini sometimes adds."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _fix_trailing_commas(text: str) -> str:
    """Remove trailing commas before } or ] (invalid JSON)."""
    return re.sub(r",\s*([}\]])", r"\1", text)


def _fix_unquoted_nan_inf(text: str) -> str:
    """Replace bare NaN / Infinity (Python-isms) with null."""
    text = re.sub(r"\bNaN\b", "null", text)
    text = re.sub(r"\bInfinity\b", "null", text)
    text = re.sub(r"\b-Infinity\b", "null", text)
    return text


def _log_replaced_chars(original: str, cleaned: str) -> None:
    """Log any characters that were changed so issues are visible in the console."""
    changed = [
        (i, repr(original[i]), repr(cleaned[i]))
        for i in range(min(len(original), len(cleaned)))
        if original[i] != cleaned[i]
    ]
    if len(cleaned) != len(original):
        logger.debug(
            "json_cleaner: length changed %d → %d chars",
            len(original),
            len(cleaned),
        )
    for pos, old, new in changed[:20]:  # cap log spam
        logger.debug("json_cleaner: pos=%d  %s → %s", pos, old, new)


# ---------------------------------------------------------------------------
# JSON extraction from messy / partial string
# ---------------------------------------------------------------------------


def _try_extract_json(text: str) -> dict | list | None:
    """
    Last-resort attempt to extract a valid JSON object or array from a string
    that may contain surrounding text, truncation, or partial content.

    Strategy:
      1. Find the first { or [ and attempt to parse from there
      2. If that fails due to truncation, walk backwards from the end
         removing characters until we find the last valid } or ]
         and attempt to close the structure cleanly
      3. Return parsed result or None if all attempts fail

    This handles the most common Gemini failure mode: a response that is
    mostly valid JSON but truncated at the end due to hitting max_output_tokens.
    """
    text = text.strip()

    # --- Step 1: find the opening brace/bracket ---
    start_obj = text.find("{")
    start_arr = text.find("[")

    if start_obj == -1 and start_arr == -1:
        logger.debug("json_cleaner._try_extract_json: no {{ or [ found in text")
        return None

    # Start at whichever comes first
    start = min(pos for pos in (start_obj, start_arr) if pos != -1)

    candidate = text[start:]

    # --- Step 2: try parsing as-is first ---
    try:
        result = json.loads(candidate)
        logger.debug("json_cleaner._try_extract_json: parsed successfully from pos %d", start)
        return result
    except json.JSONDecodeError:
        pass

    # --- Step 3: truncation recovery ---
    logger.debug("json_cleaner._try_extract_json: attempting truncation recovery...")

    # Track every open { and [ outside strings, so the closers can be written
    # in the right order. (The base counted only the outermost bracket type and
    # closed an item list with "}]", which left the root object open.)
    stack: list[str] = []
    in_string = False
    escape_next = False

    for ch in candidate:
        if escape_next:
            escape_next = False
            continue
        if ch == "\\":
            escape_next = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch in "{[":
            stack.append("}" if ch == "{" else "]")
        elif ch in "}]" and stack:
            stack.pop()

    depth = len(stack)
    if depth > 0:
        # Structure is open: strip the trailing incomplete token, then close it.
        truncated = candidate.rstrip()
        truncated = re.sub(r',\s*"[^"]*$', "", truncated)  # dangling key with no value
        truncated = re.sub(r",\s*$", "", truncated)  # trailing comma
        truncated = re.sub(r":\s*$", "", truncated)  # dangling colon
        truncated = re.sub(r':\s*"[^"]*$', "", truncated)  # partial string value
        truncated = re.sub(r',\s*"[^"]*"\s*$', "", truncated)  # key left without its value
        truncated = re.sub(r",\s*$", "", truncated)
        closers = "".join(reversed(stack))

        recovered = truncated + closers
        try:
            result = json.loads(recovered)
            logger.warning(
                "json_cleaner._try_extract_json: recovered truncated JSON — "
                "closed %d open structure(s). Some data at the end may be missing.",
                depth,
            )
            return result
        except json.JSONDecodeError as e:
            logger.debug("json_cleaner._try_extract_json: truncation recovery failed: %s", e)

    return None


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def clean_json_string(raw: str) -> str:
    """
    Apply the full cleaning pipeline to a raw string that should contain JSON.

    Steps (in order):
      1. Strip markdown code fences
      2. Replace known bad characters
      3. NFKC unicode normalisation
      4. Strip illegal control characters
      5. Fix trailing commas
      6. Fix bare NaN / Infinity literals

    Returns the cleaned string (does NOT parse it — caller does json.loads).
    Raises ValueError if the result is empty after cleaning.
    """
    if not raw:
        raise ValueError("json_cleaner: received empty string")

    cleaned = raw

    cleaned = _strip_json_fences(cleaned)
    cleaned = _replace_known_chars(cleaned)
    cleaned = _normalize_unicode(cleaned)
    cleaned = _strip_control_chars(cleaned)
    cleaned = _fix_trailing_commas(cleaned)
    cleaned = _fix_unquoted_nan_inf(cleaned)

    _log_replaced_chars(raw, cleaned)

    if not cleaned.strip():
        raise ValueError("json_cleaner: string is empty after cleaning")

    return cleaned


def safe_json_loads(raw: str, context: str = "") -> dict:
    """
    Clean *raw* then parse it as JSON.

    Parsing strategy (in order):
      1. Run full cleaning pipeline via clean_json_string
      2. Attempt json.loads on cleaned string
      3. If that fails, attempt _try_extract_json for truncation recovery
      4. If all attempts fail, raise JSONDecodeError with enriched message

    Args:
        raw:     The raw string from Gemini (may contain bad chars, fences, etc.)
        context: Optional label for error messages (e.g. "invoice_items").

    Returns:
        Parsed dict/list.

    Raises:
        json.JSONDecodeError with an enriched message showing the problem area.
    """
    label = f"[{context}] " if context else ""

    try:
        cleaned = clean_json_string(raw)
    except ValueError as exc:
        raise json.JSONDecodeError(str(exc), raw, 0) from exc

    # --- Attempt 1: standard parse ---
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as exc:
        start = max(0, exc.pos - 40)
        end = min(len(cleaned), exc.pos + 40)
        snippet = repr(cleaned[start:end])
        logger.warning(
            "%sInitial json.loads failed at pos %d: %s | context: ...%s...",
            label,
            exc.pos,
            exc.msg,
            snippet,
        )

    # --- Attempt 2: extraction + truncation recovery ---
    logger.warning("%sFalling back to _try_extract_json...", label)
    recovered = _try_extract_json(cleaned)
    if recovered is not None:
        logger.warning("%sSuccessfully recovered JSON via _try_extract_json.", label)
        return recovered

    # --- All attempts failed — raise with full context ---
    try:
        json.loads(cleaned)
    except json.JSONDecodeError as exc:
        start = max(0, exc.pos - 40)
        end = min(len(cleaned), exc.pos + 40)
        snippet = repr(cleaned[start:end])
        raise json.JSONDecodeError(
            f"{label}JSON parse failed at pos {exc.pos}: {exc.msg}\n  Context: ...{snippet}...",
            cleaned,
            exc.pos,
        ) from exc
