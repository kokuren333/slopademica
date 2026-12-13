import unicodedata
from collections import defaultdict, deque
from typing import Iterable, Iterator, Tuple


_SNIPPET_LENGTH = 200
_ELLIPSIS = "…"


def fold(s: str) -> str:
    return unicodedata.normalize("NFKC", s).casefold()


def _source_spans(text: str, normalized: str) -> Iterator[Tuple[int, int]]:
    """Yield the original text span for each NFKC character."""
    if text == normalized:
        for i in range(len(text)):
            yield i, i + 1
        return

    # Compatibility decomposition preserves the source of each component.
    # Canonical ordering is stable for identical components, so their
    # original positions can be consumed in occurrence order.
    positions = defaultdict(deque)
    for i, char in enumerate(text):
        for component in unicodedata.normalize("NFKD", char):
            positions[component].append(i)

    # Decompose each composed character to recover all contributing
    # positions, including separate kana and voiced sound marks.
    for char in normalized:
        start = len(text)
        end = 0
        for component in unicodedata.normalize("NFD", char):
            i = positions[component].popleft()
            start = min(start, i)
            end = max(end, i + 1)
        yield start, end


def _original_span(
    text: str, normalized: str, first: int, last: int
) -> Tuple[int, int]:
    """Map a half-open casefolded match interval to original offsets."""
    start = len(text)
    end = 0
    offset = 0

    for char, (left, right) in zip(normalized, _source_spans(text, normalized)):
        next_offset = offset + len(char.casefold())
        if next_offset > first and offset < last:
            start = min(start, left)
            end = max(end, right)
        offset = next_offset
        if offset >= last:
            break

    return start, end


def _is_mark(char: str) -> bool:
    return char in "\uff9e\uff9f" or unicodedata.category(char).startswith("M")


def _excerpt(text: str, start: int, end: int) -> str:
    """Return a centered excerpt without splitting a combining sequence."""
    length = len(text)
    width = max(_SNIPPET_LENGTH, end - start)
    left = max(0, start - (width - (end - start)) // 2)
    right = min(length, left + width)
    left = max(0, right - width)

    while 0 < left < length and _is_mark(text[left]):
        left -= 1
    while right < length and _is_mark(text[right]):
        right += 1

    return (
        (_ELLIPSIS if left else "")
        + text[left:right]
        + (_ELLIPSIS if right < length else "")
    )


def snippet(text: str, terms: Iterable[str]) -> str:
    """Return original text around the earliest already-folded search term."""
    if len(text) <= _SNIPPET_LENGTH:
        return text

    if isinstance(terms, str):
        terms = (terms,)

    needles = {term for term in terms if term}
    if not needles:
        return _excerpt(text, 0, 0)

    normalized = unicodedata.normalize("NFKC", text)
    folded = normalized.casefold()

    first = len(folded)
    last = 0
    for term in needles:
        index = folded.find(term)
        if index < 0:
            continue
        if index < first:
            first = index
            last = index + len(term)
        elif index == first:
            last = max(last, index + len(term))

    if not last:
        return _excerpt(text, 0, 0)

    start, end = _original_span(text, normalized, first, last)
    return _excerpt(text, start, end)
