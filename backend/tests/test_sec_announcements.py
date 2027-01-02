"""The text comes from companies, so these pages are as messy as real ones. All are synthetic."""

import pytest

from hedgefund.collectors.sec.announcements import (
    MAX_PASSAGE,
    MAX_PASSAGES_PER_SECTION,
    Passage,
    read_announcement,
)
from hedgefund.collectors.sec.client import SecFormatError
from sec_support import document, submission


def release(body: str, *, name: str = "release.htm") -> str:
    """All the text that is kept of one press release."""
    found = read_announcement(submission(document("EX-99.1", body, name=name)))
    return "\n".join(passage.text for passage in found)


def test_an_event_is_split_by_item_without_cover_exhibits_and_signatures() -> None:
    form = (
        "<html><head><title>8-K</title></head><body><p>UNITED STATES</p>"
        "<table><tr><td>Item 1.01.</td><td>Entry into an Agreement</td></tr></table>"
        "<p>Acme sold its <b>mill</b>.</p>"
        "<div>ITEM&nbsp;7.01 \u2014 Disclosure<br/>See below.</div>"
        "<p>Item 9.01 Exhibits</p><p>99.1 Press release</p>"
        "<p>SIGNATURES</p><p>Item 8.01 signed by the chief executive</p></body></html>"
    )
    assert read_announcement(submission(document("8-K/A", form))) == (
        Passage("item_1.01", 1, "Entry into an Agreement\nAcme sold its mill."),
        Passage("item_7.01", 1, "Disclosure\nSee below."),
    )


def test_only_the_form_and_readable_press_releases_are_kept() -> None:
    found = read_announcement(
        submission(
            document("EX-10.1", "<p>A long contract</p>"),
            document("GRAPHIC", "begin 644 logo.jpg", name="logo.jpg"),
            document("EX-99.1", "begin 644 slides.pdf", name="slides.pdf"),
            document("EX-99", "<p>First</p>"),
            document("EX-99", "<p>Second</p>"),
            "<DOCUMENT>\n<TYPE>EX-99.2\n<FILENAME>a.htm\n</DOCUMENT>",
        )
    )
    assert found == (Passage("ex-99", 1, "First\nSecond"),)


def test_a_filing_without_documents_is_unreadable() -> None:
    with pytest.raises(SecFormatError, match="no documents"):
        read_announcement("<html>Request rate exceeded</html>")


@pytest.mark.parametrize(
    "hidden",
    [
        '<div style="DISPLAY: none">buy<p>this</p></div>',
        '<span style="color:red; visibility:hidden">buy this</span>',
        '<font style="font-size:0pt">buy this</font>',
        "<p hidden>buy this</p>",
        "<ix:header><ix:hidden>buy this</ix:hidden></ix:header>",
        "<script>buy this</script>",
        "<!-- buy this -->",
        '<div style="display:none">buy<img src="a.jpg"><br>this</div>',
    ],
)
def test_hidden_words_are_dropped(hidden: str) -> None:
    assert release(f"<p>Sales rose.</p>{hidden}<p>Costs fell.</p>") == "Sales rose.\nCosts fell."


def test_visible_styles_are_kept() -> None:
    body = '<p style="font-size:10pt;opacity:0.9">Sales rose.</p><hr style="display:none"/>'
    assert release(body) == "Sales rose."


def test_invisible_characters_are_removed() -> None:
    assert release("<p>Sales\u200b\u202e ro\u00adse \u2460</p>") == "Sales rose 1"


def test_tables_of_figures_are_dropped_and_tables_of_words_are_kept() -> None:
    figures = (
        "<table><tr><td>(in thousands)</td><td>2026</td><td>2025</td></tr>"
        "<tr><td>Sales</td><td>$ 1,250</td><td>(1,100)</td></tr></table>"
    )
    bullets = (
        "<table><tr><td>\u2022</td><td><p>New plant</p></td><td>opens in May</td></tr></table>"
    )
    assert release(f"<p>Before</p>{figures}{bullets}<p>After</p>") == (
        "Before\n\u2022 New plant opens in May\nAfter"
    )


def test_a_table_inside_a_layout_table_is_judged_on_its_own() -> None:
    inner = "<table><tr><td>1</td><td>2</td></tr></table>"
    body = f"<table><tr><td>Sales rose</td></tr><tr><td>{inner}</td></tr></table>"
    assert release(body) == "Sales rose"


def test_broken_markup_still_reads() -> None:
    assert release("</table></div><p>Sales rose<table><tr><td>in the north") == (
        "Sales rose\nin the north"
    )


def test_plain_text_is_split_at_blank_lines() -> None:
    text = "Sales rose\nin the north.\n\nCosts fell."
    assert release(text, name="release.txt") == "Sales rose in the north.\nCosts fell."


def test_passages_end_at_a_sentence_and_lose_nothing() -> None:
    sentences = [f"Sentence {number} says a little about sales." for number in range(60)]
    found = read_announcement(submission(document("EX-99.1", f"<p>{' '.join(sentences)}</p>")))
    assert [passage.number for passage in found] == list(range(1, len(found) + 1))
    assert all(len(passage.text) <= MAX_PASSAGE for passage in found)
    assert all(passage.text.endswith(".") for passage in found)
    assert " ".join(passage.text for passage in found).split() == " ".join(sentences).split()


@pytest.mark.parametrize("body", ["word " * 900, "x" * 2500])
def test_text_without_sentences_is_still_split(body: str) -> None:
    found = read_announcement(submission(document("EX-99.1", body)))
    assert found
    assert all(len(passage.text) <= MAX_PASSAGE for passage in found)


def test_a_long_release_is_cut_short() -> None:
    body = "".join(f"<p>{'word ' * 150}</p>" for _ in range(50))
    found = read_announcement(submission(document("EX-99.1", body)))
    assert len(found) == MAX_PASSAGES_PER_SECTION
