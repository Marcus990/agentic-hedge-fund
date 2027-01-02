"""Takes the readable text out of an 8-K and the press releases attached to it.

The text is split into short passages, so an agent cites the one that it relies on, and a
number is checked against that passage rather than against a whole document. Companies write
this text themselves, so it is untrusted data. Nothing here interprets it, and hidden
elements and invisible characters are dropped, because a person would not see them.
"""

import re
import unicodedata
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from html.parser import HTMLParser
from itertools import islice
from pathlib import PurePosixPath

from hedgefund.collectors.sec.client import SecFormatError

MAX_PASSAGE = 1000
"""Characters. Long enough for a full thought, short enough to check a number against."""
MAX_PASSAGES_PER_SECTION = 8
"""Releases open with what matters and end with boilerplate."""

_DOCUMENT = re.compile(r"<DOCUMENT>(.*?)</DOCUMENT>", re.DOTALL)
_BODY = re.compile(r"<TEXT>(.*)</TEXT>", re.DOTALL)
_FORM = re.compile(r"8-K(?:/A)?")
_RELEASE = re.compile(r"EX-99(?:\.\w+)*")
_READABLE = frozenset({".htm", ".html", ".txt"})
_ITEM = re.compile(r"item\s+(\d\.\d{2})\b[\s.:\u2013\u2014-]*", re.IGNORECASE)
_SIGNATURES = re.compile(r"signatures?", re.IGNORECASE)
_EXHIBIT_LIST = "9.01"
_SENTENCE_END = re.compile(r"(?<=[.!?;])\s+")

_BLOCKS = frozenset(
    {"address", "blockquote", "br", "center", "dd", "div", "dl", "dt", "h1", "h2", "h3", "h4"}
    | {"h5", "h6", "hr", "li", "ol", "p", "pre", "section", "table", "title", "tr", "ul"}
)
_UNSEEN = frozenset({"head", "ix:header", "noscript", "script", "style", "template", "title"})
_VOID = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr"}
)
_HIDDEN_STYLE = re.compile(
    r"display:none|visibility:hidden|(?:^|;)(?:opacity|font-size):0(?:\.0*)?(?:p[tx]|em|%)?(?:;|!|$)"
)
_FIGURE = re.compile(r"[($\s-]*[\d.,]+[)%\s]*|[-\u2013\u2014$%()\s]+")
_MOSTLY_FIGURES = 1 / 3


@dataclass(frozen=True)
class Passage:
    section: str
    """Where it stands: `item_1.01` of the 8-K, or an exhibit such as `ex-99.1`."""
    number: int
    """Its place in the section, from 1."""
    text: str


def read_announcement(submission: str) -> tuple[Passage, ...]:
    """Passages from the full text file that EDGAR keeps for one 8-K.

    Empty if the company attached only pictures or PDF files.
    """
    documents = _DOCUMENT.findall(submission)
    if not documents:
        raise SecFormatError("a filing contains no documents")
    sections: dict[str, list[str]] = {}
    for document in documents:
        kind = _tag(document, "TYPE").upper()
        body = _BODY.search(document)
        suffix = PurePosixPath(_tag(document, "FILENAME").lower()).suffix
        if body is None or suffix not in _READABLE:
            continue
        if _FORM.fullmatch(kind):
            for section, line in _by_item(_lines(body[1])):
                sections.setdefault(section, []).append(line)
        elif _RELEASE.fullmatch(kind):
            # Some companies give several exhibits the same number.
            sections.setdefault(kind.lower(), []).extend(_lines(body[1]))
    return tuple(
        Passage(section, number, text)
        for section, lines in sections.items()
        for number, text in enumerate(islice(_passages(lines), MAX_PASSAGES_PER_SECTION), start=1)
    )


def _tag(document: str, name: str) -> str:
    """EDGAR's own tags take one line each and are never closed."""
    found = re.search(rf"^<{name}>(.*)$", document, re.MULTILINE)
    return found[1].strip() if found else ""


def _by_item(lines: Iterable[str]) -> Iterator[tuple[str, str]]:
    """Lines under their item, without the cover page, the exhibit list and the signatures."""
    item = None
    for line in lines:
        if _SIGNATURES.fullmatch(line):
            return
        if heading := _ITEM.match(line):
            item, line = heading[1], line[heading.end() :]  # noqa: PLW2901
        if item is not None and item != _EXHIBIT_LIST and line:
            yield f"item_{item}", line


def _passages(lines: Iterable[str]) -> Iterator[str]:
    """Join short lines and split long ones, at the end of a sentence where possible."""
    passage = ""
    for piece in (piece for line in lines for piece in _pieces(line)):
        if passage and len(passage) + 1 + len(piece) > MAX_PASSAGE:
            yield passage
            passage = ""
        passage = f"{passage}\n{piece}" if passage else piece
    if passage:
        yield passage


def _pieces(line: str) -> Iterator[str]:
    if len(line) <= MAX_PASSAGE:
        yield line
        return
    piece = ""
    for part in _SENTENCE_END.split(line):
        # A single sentence can be too long as well, and then it breaks between words.
        for word in [part] if len(part) <= MAX_PASSAGE else part.split():
            if piece and len(piece) + 1 + len(word) > MAX_PASSAGE:
                yield piece
                piece = ""
            piece = f"{piece} {word}" if piece else word[:MAX_PASSAGE]
    yield piece


def _lines(document: str) -> tuple[str, ...]:
    reader = _VisibleText()
    reader.feed(document)
    reader.close()
    return reader.lines()


class _VisibleText(HTMLParser):
    """Collects the words a person would see, one line for each block or table row.

    Tables of figures are left out. Their units stand in a heading ("in thousands"), so a
    number read on its own misleads, and the same figures arrive through company facts.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._lines: list[str] = []
        self._line: list[str] = []
        self._hidden: list[str] = []
        """Open tags from the outermost hidden one inwards. Nothing inside it is kept."""
        self._tables: list[_Table] = []

    def lines(self) -> tuple[str, ...]:
        self._end_line()
        while self._tables:  # A table that was never closed.
            self._end_table()
        return tuple(self._lines)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._hidden or tag in _UNSEEN or _is_hidden(attrs):
            if tag not in _VOID:
                self._hidden.append(tag)
            return
        if tag in _BLOCKS and not (self._tables and tag not in {"tr", "table"}):
            self._end_line()
        elif tag in _BLOCKS or tag in {"td", "th"}:
            self._line.append(" ")
        if tag == "table":
            self._tables.append(_Table(len(self._lines)))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """A tag closed at once holds nothing, so it can only break a line."""
        if tag in _BLOCKS and not self._hidden and not _is_hidden(attrs):
            self._line.append(" ") if self._tables else self._end_line()

    def handle_endtag(self, tag: str) -> None:
        if self._hidden:
            if tag in self._hidden:
                while self._hidden.pop() != tag:
                    pass
            return
        if tag == "table" and self._tables:
            self._end_line()
            self._end_table()
        elif tag == "tr" or (tag in _BLOCKS and not self._tables):
            self._end_line()
        elif tag in _BLOCKS or tag in {"td", "th"}:
            self._line.append(" ")

    def handle_data(self, data: str) -> None:
        if self._hidden:
            return
        if self._tables:
            self._tables[-1].add(data)
            self._line.append(data)
            return
        # A plain text file has no tags, so its blank lines separate the paragraphs.
        first, *others = re.split(r"\n\s*\n", data)
        self._line.append(first)
        for paragraph in others:
            self._end_line()
            self._line.append(paragraph)

    def _end_line(self) -> None:
        line = _clean("".join(self._line))
        self._line.clear()
        if line:
            self._lines.append(line)

    def _end_table(self) -> None:
        table = self._tables.pop()
        if table.is_mostly_figures:
            del self._lines[table.first_line :]


class _Table:
    def __init__(self, first_line: int) -> None:
        self.first_line = first_line
        self._texts = 0
        self._figures = 0

    def add(self, text: str) -> None:
        text = _clean(text)
        if text:
            self._texts += 1
            self._figures += _FIGURE.fullmatch(text) is not None

    @property
    def is_mostly_figures(self) -> bool:
        return self._texts > 0 and self._figures / self._texts > _MOSTLY_FIGURES


def _is_hidden(attrs: Sequence[tuple[str, str | None]]) -> bool:
    return any(
        name == "hidden"
        or (name == "style" and _HIDDEN_STYLE.search(re.sub(r"\s", "", (value or "").lower())))
        for name, value in attrs
    )


def _clean(text: str) -> str:
    """One line of plain characters. Invisible ones could hide words from a reader."""
    spaced = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text))
    return "".join(c for c in spaced if not unicodedata.category(c).startswith("C")).strip()
