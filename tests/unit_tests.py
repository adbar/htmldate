"""
Unit tests for the htmldate library.
"""

import datetime
import importlib
import io
import logging
import os
import re
import subprocess
import sys
import time

from collections import Counter
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

import pytest

from lxml import etree, html

from htmldate.cli import cli_examine, main, parse_args, process_args
from htmldate.core import (
    COPYRIGHT_PATTERN,
    DATESTRINGS_PATTERN,
    MMYYYY_PATTERN,
    PAGE_PATTERNS,
    SIMPLE_PATTERN,
    SLASHES_PATTERN,
    THREE_PATTERN,
    YYYYMM_PATTERN,
    date_candidates,
    examine_elements,
    examine_header,
    examine_text,
    find_date,
    search_page,
    search_pattern,
    select_candidate,
    SELECT_YMD_PATTERN,
    THREE_LOOSE_PATTERN,
)
from htmldate.extractors import (
    custom_parse,
    discard_unwanted,
    external_date_parser,
    get_external_parser,
    idiosyncrasies_search,
    json_search,
    parse_timestamp,
    regex_parse,
    try_date_expr,
    FAST_PREPEND,
    MONTHS,
    MONTH_KEYS,
    MONTH_NUMBERS,
    _fold_month_name,
)
from htmldate.meta import reset_caches
from htmldate.settings import MIN_DATE
from htmldate.utils import (
    Extractor,
    clean_html,
    decode_file,
    detect_encoding,
    fetch_url,
    is_dubious_html,
    load_html,
    remove_if_attached,
    repair_faulty_html,
)
from htmldate.validators import (
    get_max_date,
    get_min_date,
    is_valid_format,
    pick,
    validate,
    validate_ymd,
)


TEST_DIR = os.path.abspath(os.path.dirname(__file__))

LATEST_POSSIBLE = datetime.datetime.now()

OPTIONS = Extractor(True, LATEST_POSSIBLE, MIN_DATE, True)

logging.basicConfig(stream=sys.stdout, level=logging.DEBUG)


def ymd(date):
    "Format a datetime result for comparison."
    return date.strftime("%Y-%m-%d") if date else None


def parse(string, extensive=True):
    "try_date_expr with the default date range."
    return ymd(try_date_expr(string, extensive, MIN_DATE, LATEST_POSSIBLE))


HEAD = "<html><head>{}</head><body></body></html>"
BODY = "<html><body>{}</body></html>"


def test_input():
    """test if loaded strings/trees are handled properly"""
    assert is_dubious_html("This is a string.") is True

    htmlstring = "<!DOCTYPE html PUBLIC />\n<html></html>"
    beginning = htmlstring[:50].lower()
    assert repair_faulty_html(htmlstring, beginning) == "\n<html></html>"

    htmlstring = "<html>\n</html>"
    beginning = htmlstring[:50].lower()
    assert repair_faulty_html(htmlstring, beginning) == htmlstring

    htmlstring = "<html/>\n</html>"
    beginning = htmlstring[:50].lower()
    assert repair_faulty_html(htmlstring, beginning) == "<html>\n</html>"

    htmlstring = '<!DOCTYPE html>\n<html lang="en-US"/>\n<head/>\n<body/>\n</html>'
    beginning = htmlstring[:50].lower()
    assert (
        repair_faulty_html(htmlstring, beginning)
        == '<!DOCTYPE html>\n<html lang="en-US">\n<head/>\n<body/>\n</html>'
    )

    with pytest.raises(TypeError) as err:
        assert load_html(123) is None
    assert "incompatible" in str(err.value)
    assert load_html("<" * 100) is None
    assert load_html("<xml><body>ABC</body></xml>") is None
    assert load_html("<html><body>XYZ</body></html>") is not None
    assert load_html(b"<html><body>XYZ</body></html>") is not None
    assert load_html(b"<" * 100) is None
    assert load_html(b"<html><body>\x2f\x2e\x9f</body></html>") is not None
    with patch("htmldate.utils.fetch_url", return_value="<html><body>x</body></html>"):
        assert load_html("https://example.org") is not None
    # an already-parsed tree is returned as-is
    assert load_html(html.fromstring("<html><body>x</body></html>")) is not None
    # encoding declaration
    assert (
        load_html(
            '<?xml version="1.0" encoding="utf-8"?><!DOCTYPE html><html lang="en"><head><meta charset="utf-8"/><meta http-equiv="Content-Type" content="text/html; charset=utf-8"/></head><body><p>A</p><p>B</p></body></html>'
        )
        is not None
    )
    # find_date logic
    with pytest.raises(TypeError):
        assert find_date(None) is None
    # an ElementTree needs .getroot() first
    with pytest.raises(TypeError):
        find_date(html.parse(io.StringIO("<html><body>x</body></html>")))
    assert find_date("<" * 100) is None
    assert find_date("<html></html>", verbose=True) is None
    assert find_date("<html><body>\u0008this\xdf\n\u001f+\uffff</body></html>") is None
    htmldoc = '<html><body><svg></svg><span class="entry-date">July 12th, 2016</span></body></html>'
    assert find_date(htmldoc.encode("utf-8")) == "2016-07-12"
    # a tree given by the caller is not cleaned in place
    mytree = html.fromstring(htmldoc)
    before = etree.tostring(mytree)
    assert find_date(mytree) == "2016-07-12"
    assert etree.tostring(mytree) == before

    # min and max date output
    assert get_min_date("2020-02-20").date() == datetime.date(2020, 2, 20)
    assert get_min_date(None).date() == datetime.date(1995, 1, 1)
    assert get_min_date("3030-30-50").date() == datetime.date(1995, 1, 1)
    assert get_min_date(datetime.datetime(1990, 1, 1)) == datetime.datetime(1990, 1, 1)
    assert get_min_date("2020-02-20T13:30:00") == datetime.datetime(2020, 2, 20, 13, 30)

    assert get_max_date("2020-02-20").date() == datetime.date(2020, 2, 20)
    assert get_max_date(None).date() == datetime.date.today()
    assert get_max_date("3030-30-50").date() == datetime.date.today()
    assert get_max_date(datetime.datetime(3000, 1, 1)) == datetime.datetime(3000, 1, 1)
    assert get_max_date("2020-02-20T13:30:00") == datetime.datetime(2020, 2, 20, 13, 30)


def test_sanity():
    """Test if function arguments are interpreted and processed correctly."""
    mytree = html.fromstring("<html><body><p>Test.</p></body></html>")
    result = examine_elements(mytree.xpath(".//p"), OPTIONS)
    assert result is None
    mytree = html.fromstring("<html><body><p>1999/03/05</p></body></html>")
    result = examine_elements(mytree.xpath(".//p"), OPTIONS)
    assert result is not None
    # early-exit guards in examine_text
    assert examine_text("  ab  ", OPTIONS) is None
    assert examine_text("a   b   c", OPTIONS) is None
    # wrong field values in output format
    assert is_valid_format("%Y-%m-%d") is True
    assert is_valid_format("%M-%Y") is True
    assert is_valid_format("ABC") is False
    assert is_valid_format(123) is False
    assert is_valid_format(("a", "b")) is False
    tree = discard_unwanted(
        html.fromstring(
            '<html><body><div id="wm-ipp">000</div><div>AAA</div></body></html>'
        )
    )
    assert tree.find('.//div[@id="wm-ipp"]') is None  # archive.org banner removed
    assert "AAA" in tree.text_content()  # real content kept
    parent = html.fromstring("<div><p></p></div>")
    child = parent[0]
    remove_if_attached(child)
    assert child.getparent() is None and len(parent) == 0
    remove_if_attached(child)  # detached: no-op
    # nested matches do not stop the cleaning, tails are kept
    tree = clean_html(
        html.fromstring(
            "<div><video><track></video>a<iframe></iframe>b<object><embed></object>c<svg></svg>d</div>"
        ),
        ["video", "track", "iframe", "object", "embed", "svg"],
    )
    assert len(tree) == 0 and tree.text == "abcd"
    # reset caches
    old_values = try_date_expr.cache_info()
    is_valid_format("%Y")
    reset_caches()
    assert try_date_expr.cache_info() != old_values
    assert is_valid_format.cache_info().currsize == 0


def test_no_date():
    """These pages should not return any date"""
    assert find_date("<html><body>XYZ</body></html>", outputformat="123") is None
    assert (
        find_date(
            "<html><body>XYZ</body></html>", url="http://www.website.com/9999/01/43/"
        )
        is None
    )
    assert find_date("<html><body><time></time></body></html>") is None
    assert (
        find_date(
            '<html><body><abbr class="published"></abbr></body></html>',
        )
        is None
    )


# reference for date_candidates
DATE_XPATH = """
[
    contains(translate(@id|@class|@itemprop, "D", "d"), 'date') or
    contains(translate(@id|@class|@itemprop, "D", "d"), 'datum') or
    contains(translate(@itemprop, "D", "d"), 'date') or
    contains(translate(@itemprop, "D", "d"), 'datum') or
    contains(translate(@id|@class, "M", "m"), 'meta') or
    contains(@id|@class, 'time') or
    contains(@id|@class, 'publish') or
    contains(@id|@class, 'footer') or
    contains(@class, 'info') or
    contains(@class, 'post_detail') or
    contains(@class, 'block-content') or
    contains(@class, 'byline') or
    contains(@class, 'subline') or
    contains(@class, 'posted') or
    contains(@class, 'submitted') or
    contains(@class, 'created-post') or
    contains(@class, 'publication') or
    contains(@class, 'author') or
    contains(@class, 'autor') or
    contains(@class, 'field-content') or
    contains(@class, 'fa-clock-o') or
    contains(@class, 'fa-calendar') or
    contains(@class, 'fecha') or
    contains(@class, 'parution') or
    contains(@id, 'footer-info-lastmod')
] |
.//footer | .//small
"""


def test_date_candidates_match_xpath():
    docs = [
        # attribute order
        (
            '<html><body><div itemprop="date" class="x" id="y">a</div>'
            '<div id="y" itemprop="date" class="x">b</div>'
            '<div class="x" itemprop="y" id="meta">c</div>'
            '<div id="Meta" itemprop="y" class="x">d</div>'
            '<div class="x" id="footer-info-lastmod">e</div>'
            '<div class="x" itemprop="datePublished">f</div>'
            '<div id="x" itemprop="Datum">g</div></body></html>'
        ),
        # case folding, itemprop alone, empty values
        (
            '<html><body><div class="DATE">a</div><div class="Datum">b</div>'
            '<div itemprop="datePublished">c</div><div itemprop="meta">d</div>'
            '<div class="" id="date">e</div><div class="">f</div></body></html>'
        ),
        # footer/small, non-fast tags, comments, PIs
        (
            '<html><body><footer><small class="x"><footer>a</footer></small></footer>'
            '<article class="date">b</article><a class="byline">c</a>'
            '<!--c--><?pi x?><p class="fecha">d</p></body></html>'
        ),
    ]
    for doc in docs:
        for tree in (load_html(doc), etree.fromstring(doc)):
            for extensive, prepend in ((True, ".//*"), (False, FAST_PREPEND)):
                assert date_candidates(tree, extensive) == tree.xpath(
                    prepend + DATE_XPATH
                )


def test_exact_date():
    """These pages should return an exact date"""
    bug54 = '<time class="Feed-module--feed__item-meta-time--3t1fg" dateTime="November 29, 2020">November 2020</time>'
    feb30 = BODY.format("<p>Dieses Datum ist leider ungültig: 30. Februar 2018.</p>")
    spip = BODY.format(
        '<div class="spip spip-block-right" style="text-align:right;">Le 26 juin 2019</div>'
    )
    pubtime = '<html><meta><meta property="article:published_time" content="1991-01-02T01:01:00+0{}:00"></meta><body></body></html>'
    for doc, expected in (
        ## meta in header
        (
            HEAD.format('<meta property="dc:created" content="2017-09-01"/>'),
            "2017-09-01",
        ),
        (HEAD.format('<meta name="created" content="2017-01-09"/>'), "2017-01-09"),
        (
            HEAD.format('<meta property="article:published_time" content="2025-10"/>'),
            "2025-10-01",
        ),
        (HEAD.format("<meta/>"), None),
        (
            HEAD.format(
                '<meta name="og:url" content="http://www.example.com/2018/02/01/entrytitle"/>'
            ),
            "2018-02-01",
        ),
        (
            HEAD.format('<meta itemprop="datecreated" datetime="2018-02-02"/>'),
            "2018-02-02",
        ),
        (
            HEAD.format('<meta itemprop="datemodified" content="2018-02-04"/>'),
            "2018-02-04",
        ),
        (
            HEAD.format('<meta http-equiv="last-modified" content="2018-02-05"/>'),
            "2018-02-05",
        ),
        (HEAD.format('<meta name="Publish_Date" content="02.02.2004"/>'), "2004-02-02"),
        (HEAD.format('<meta name="pubDate" content="2018-02-06"/>'), "2018-02-06"),
        (HEAD.format('<meta pubdate="pubDate" content="2018-02-06"/>'), "2018-02-06"),
        (
            HEAD.format('<meta itemprop="DateModified" datetime="2018-02-06"/>'),
            "2018-02-06",
        ),
        (HEAD.format('<meta name="DC.Issued" content="2021-07-13"/>'), "2021-07-13"),
        # recognized attributes without a usable date
        (HEAD.format('<meta itemprop="datePublished" content="nonsense"/>'), None),
        (HEAD.format('<meta itemprop="copyrightyear" datetime="x"/>'), None),
        (HEAD.format('<meta itemprop="name" content="x"/>'), None),
        (HEAD.format('<meta content="x"/>'), None),
        (HEAD.format('<meta itemprop="copyrightyear" content="nonsense"/>'), None),
        (HEAD.format('<meta pubdate="other" content="x"/>'), None),
        (HEAD.format('<meta http-equiv="refresh" content="5"/>'), None),
        ## time in document body
        (BODY.format('<time datetime="08:00">'), None),
        (BODY.format('<time datetime="2014-07-10 08:30:45.687">'), "2014-07-10"),
        (
            '<html><head></head><body><time class="entry-time" itemprop="datePublished" datetime="2018-04-18T09:57:38+00:00"></body></html>',
            "2018-04-18",
        ),
        (
            BODY.format(
                '<footer class="article-footer"><p class="byline">Veröffentlicht am <time class="updated" datetime="2019-01-03T14:56:51+00:00">3. Januar 2019 um 14:56 Uhr.</time></p></footer>'
            ),
            "2019-01-03",
        ),
        (
            BODY.format(
                '<footer class="article-footer"><p class="byline">Veröffentlicht am <time class="updated" datetime="2019-01-03T14:56:51+00:00"></time></p></footer>'
            ),
            "2019-01-03",
        ),
        (BODY.format("<time>2018-01-04</time>"), "2018-01-04"),
        ## precise pattern in document body
        (
            BODY.format(
                '<font size="2" face="Arial,Geneva,Helvetica">Bei <a href="../../sonstiges/anfrage.php"><b>Bestellungen</b></a> bitte Angabe der Titelnummer nicht vergessen!<br><br>Stand: 03.04.2019</font>'
            ),
            "2019-04-03",
        ),
        (
            BODY.format(
                "<div>Erstausstrahlung: 01.01.2020</div><div>Preisstand: 03.02.2022 03:00 GMT+1</div>"
            ),
            "2022-02-03",
        ),
        (BODY.format("Datum: 10.11.2017"), "2017-11-10"),
        (BODY.format("Stand: 1.4.18"), "2018-04-01"),
        # a cleaned media element (CLEANING_LIST) must not hide a nearby date
        (BODY.format("<video></video><p>2020-05-05</p>"), "2020-05-05"),
        ## abbr in document body
        # an unparseable title does not stop the scan
        (
            BODY.format(
                '<abbr class="published" title="nonsense">x</abbr><abbr class="published" title="2016-11-12">y</abbr>'
            ),
            "2016-11-12",
        ),
        (BODY.format('<abbr class="date-published">8.11.2016</abbr>'), "2016-11-08"),
        # an unparseable long text does not stop the scan
        (
            BODY.format(
                '<abbr>x</abbr><abbr class="published">nothing to see here</abbr><abbr class="published">am 12.11.16</abbr>'
            ),
            "2016-11-12",
        ),
        (
            BODY.format(
                '<abbr data-utime="143809-1078" class="something">A date</abbr>'
            ),
            None,
        ),
        (
            BODY.format('<abbr class="published" data-utime="1609459200">x</abbr>'),
            "2021-01-01",
        ),
        # a parseable timestamp whose date falls outside the allowed range
        (
            BODY.format(
                '<abbr class="published" data-utime="86400">x</abbr><p>filler text</p>'
            ),
            None,
        ),
        # an out-of-range timestamp does not hide a valid one
        (
            BODY.format(
                '<abbr data-utime="4102444800">x</abbr><abbr data-utime="1600000000">y</abbr>'
            ),
            "2020-09-13",
        ),
        ## other expressions in document body
        (BODY.format('<div class="fecha">2018-01-04</div>'), "2018-01-04"),
        (BODY.format('"datePublished":"2018-01-04"'), "2018-01-04"),
        # free text
        (BODY.format("&copy; 2017"), "2017-01-01"),
        (BODY.format("© 2017"), "2017-01-01"),
        (feb30, "2018-01-01"),
        (BODY.format("Wed, 19 Oct 2022 14:24:05 +0000"), "2022-10-19"),
        (
            BODY.format(
                '<a class="ribbon date " title="12th December 2018" href="https://example.org/" itemprop="url">Text</a>'
            ),
            "2018-12-12",
        ),
        (
            "<html><head><title>Bericht zur Coronalage vom 22.04.2020 – worauf wartet die Politik? – DIE ACHSE DES GUTEN. ACHGUT.COM</title></head></html>",
            "2020-04-22",
        ),
        ## URL in IMG
        (
            '<html><meta property="og:image" content="https://example.org/img/2019-05-05/test.jpg"><body></body></html>',
            "2019-05-05",
        ),
        (
            '<html><meta property="og:image" content="https://example.org/img/test.jpg"><body></body></html>',
            None,
        ),
        (
            BODY.format('<img src="https://example.org/img/2019-05-05/test.jpg"/>'),
            "2019-05-05",
        ),
        (BODY.format('<img src="https://example.org/img/test.jpg"/>'), None),
        (
            BODY.format(
                '<img src="https://example.org/img/2019-05-03/test.jpg"/><img src="https://example.org/img/2019-05-04/test.jpg"/><img src="https://example.org/img/2019-05-05/test.jpg"/>'
            ),
            "2019-05-05",
        ),
        (
            BODY.format(
                '<img src="https://example.org/img/2019-05-05/test.jpg"/><img src="https://example.org/img/2019-05-04/test.jpg"/><img src="https://example.org/img/2019-05-03/test.jpg"/>'
            ),
            "2019-05-05",
        ),
    ):
        assert find_date(doc) == expected, doc

    # out-of-range "data-utime" timestamps must not crash
    for utime in ("999999999999999", "99999999999999999999", "-99999999999999"):
        doc = BODY.format(
            f'<abbr class="published" data-utime="{utime}">x</abbr><p>filler text</p>'
        )
        assert find_date(doc) is None, utime

    # same result for original and updated dates
    for doc, expected in (
        (HEAD.format('<meta name="lastmodified" content="2018-02-05"/>'), "2018-02-05"),
        (
            HEAD.format('<meta itemprop="dateUpdate" datetime="2018-02-06"/>'),
            "2018-02-06",
        ),
        # removed from HTML5 https://www.w3schools.com/TAgs/att_time_datetime_pubdate.asp
        (
            BODY.format('<time datetime="2011-09-28" pubdate="pubdate"></time>'),
            "2011-09-28",
        ),
        (BODY.format('<abbr class="published">am 12.11.16</abbr>'), "2016-11-12"),
        (
            BODY.format('<abbr class="published" title="2016-11-12">x</abbr>'),
            "2016-11-12",
        ),
        (
            BODY.format(
                '<abbr data-utime="1438091078" class="something">A date</abbr>'
            ),
            "2015-07-28",
        ),
        # a rejected timestamp does not stop the title scan
        (
            BODY.format(
                '<abbr data-utime="4102444800">x</abbr><abbr class="published" title="nonsense">x</abbr><abbr class="published" title="2019-03-05">y</abbr>'
            ),
            "2019-03-05",
        ),
    ):
        for original in (True, False):
            assert find_date(doc, original_date=original) == expected, (doc, original)

    # original vs. updated dates
    for doc, original, updated in (
        (
            '<html><head><meta property="OG:Updated_Time" content="2017-09-01"/><meta property="OG:DatePublished" content="2017-07-02"/></head><body/></html>',
            "2017-07-02",
            "2017-09-01",
        ),
        (
            """<html><head>
                 <meta property="article:modified_time" content="2021-04-06T06:32:14+00:00" />
                 <meta property="article:published_time" content="2020-07-21T00:17:28+00:00" />
                 </head><body/></html>""",
            "2020-07-21",
            "2021-04-06",
        ),
        (
            """<html><head>
                 <meta property="article:published_time" content="2020-07-21T00:17:28+00:00" />
                 <meta property="article:modified_time" content="2021-04-06T06:32:14+00:00" />
                 </head><body/></html>""",
            "2020-07-21",
            "2021-04-06",
        ),
        (
            HEAD.format(
                '<meta http-equiv="last-modified" content="2018-10-01"/><meta http-equiv="date" content="2017-09-01"/>'
            ),
            "2017-09-01",
            "2018-10-01",
        ),
        (
            HEAD.format(
                '<meta http-equiv="date" content="2017-09-01"/><meta http-equiv="last-modified" content="2018-10-01"/>'
            ),
            "2017-09-01",
            "2018-10-01",
        ),
        (
            BODY.format(
                '<time datetime="2011-09-27" class="entry-date"></time><time datetime="2011-09-28" class="updated"></time>'
            ),
            "2011-09-27",
            "2011-09-28",
        ),
        (
            BODY.format(
                '<time datetime="2011-09-28" class="updated"></time><time datetime="2011-09-27" class="entry-date"></time>'
            ),
            "2011-09-27",
            "2011-09-28",
        ),
    ):
        assert find_date(doc, original_date=True) == original, doc
        assert find_date(doc, original_date=False) == updated, doc

    # publication and modification dates in meta elements with a name attribute
    published = '<meta name="article:published_time" content="2017-01-01"/>'
    for name in (
        "article:modified_time",
        "og:updated_time",
        "lastmodified",
        "dcterms.modified",
    ):
        modified = f'<meta name="{name}" content="2019-02-02"/>'
        for metas in (published + modified, modified + published):
            doc = HEAD.format(metas)
            assert find_date(doc, original_date=True) == "2017-01-01", doc
            assert find_date(doc, original_date=False) == "2019-02-02", doc
    # a modification date before the publication date changes nothing
    doc = HEAD.format(
        published + '<meta name="dcterms.modified" content="2016-12-31"/>'
    )
    assert find_date(doc, original_date=False) == "2017-01-01"
    # a timestamp of the same day completes the publication date
    doc = HEAD.format(
        '<meta name="date" content="2017-01-01"/>'
        '<meta name="article:published_time" content="2017-01-01T10:00"/>'
    )
    assert find_date(doc, outputformat="%Y-%m-%d %H:%M") == "2017-01-01 10:00"

    # other settings
    for doc, kwargs, expected in (
        (
            HEAD.format('<meta property="og:published_time" content="2017-09-01"/>'),
            {"original_date": True},
            "2017-09-01",
        ),
        (
            HEAD.format('<meta name="last-modified" content="2017-09-01"/>'),
            {"original_date": False},
            "2017-09-01",
        ),
        (
            HEAD.format('<meta http-equiv="date" content="2017-09-01"/>'),
            {"original_date": True},
            "2017-09-01",
        ),
        (
            HEAD.format('<meta property="OG:Updated_Time" content="2017-09-01"/>'),
            {"extensive_search": False},
            "2017-09-01",
        ),
        (
            HEAD.format('<Meta Property="og:updated_time" content="2017-09-01"/>'),
            {"extensive_search": False},
            "2017-09-01",
        ),
        (
            HEAD.format('<meta property="og:regDate" content="20210820030646">'),
            {"extensive_search": False},
            "2021-08-20",
        ),
        (
            BODY.format('<time datetime="2011-09-28" class="entry-date"></time>'),
            {"original_date": True},
            "2011-09-28",
        ),
        # bug #54
        (
            BODY.format(bug54),
            {"outputformat": "%Y-%m-%d %H:%M:%S"},
            "2020-11-29 00:00:00",
        ),
        (BODY.format(bug54), {"outputformat": "%Y-%m-%d"}, "2020-11-29"),
        # JSON-LD script block (json_search path)
        (
            '<html><head><script type="application/ld+json"></script>'
            '<script type="application/ld+json">{"@type":"Person"}</script>'
            '<script type="application/ld+json">{"dateline":"Berlin"}</script>'
            '<script type="application/ld+json">'
            '{"@type":"Article","datePublished":"2020-05-05"}</script></head>'
            "<body>x</body></html>",
            {"original_date": True},
            "2020-05-05",
        ),
        (feb30, {"extensive_search": False}, None),
        # in unknown div
        (spip, {"extensive_search": False}, None),
        (spip, {"extensive_search": True}, "2019-06-26"),
        # min_date parameter
        (pubtime.format(1), {"min_date": "2000-01-01"}, None),
        (pubtime.format(1), {"min_date": "1990-01-01"}, "1991-01-02"),
        (pubtime.format(0), {"min_date": "1991-01-02T01:02:00+00:00"}, None),
        (pubtime.format(0), {"min_date": "1991-01-02T01:00:00+00:00"}, "1991-01-02"),
    ):
        assert find_date(doc, **kwargs) == expected, (doc, kwargs)

    # copyrightyear reserve, with and without extensive search
    htmldoc = HEAD.format('<meta itemprop="copyrightyear" content="2017"/>')
    for extensive in (True, False):
        assert find_date(htmldoc, extensive_search=extensive) == "2017-01-01"
    assert find_date(htmldoc, outputformat="%d %B %Y") == "01 January 2017"
    # unpadded years below 1000 pass the positional check
    htmldoc = htmldoc.replace("2017", " 999")
    assert find_date(htmldoc, min_date="0500-01-01") in ("0999-01-01", "999-01-01")
    # out of range: no reserve
    assert find_date(htmldoc, extensive_search=False) is None
    # a later meta without a date keeps the reserve
    for meta in (
        '<meta name="og:url" content="https://example.org/page"/>',
        '<meta name="lastmodified" content="nonsense"/>',
        '<meta http-equiv="last-modified" content="nonsense"/>',
    ):
        htmldoc = HEAD.format(
            f'<meta property="article:published_time" content="2020-03-04"/>{meta}'
        )
        assert find_date(htmldoc, extensive_search=False) == "2020-03-04"
        htmldoc = HEAD.format(f'<meta itemprop="copyrightyear" content="2019"/>{meta}')
        assert (
            find_date(htmldoc, extensive_search=False, original_date=True)
            == "2019-01-01"
        )

    # a shortcut <time> beats an older plain <time> (not min-folded)
    for attr in ('pubdate="pubdate"', "pubdate", 'class="entry-time"'):
        htmldoc = BODY.format(
            f'<time datetime="2016-05-05" {attr}></time><time datetime="2010-01-01"></time>'
        )
        assert find_date(htmldoc, original_date=True) == "2016-05-05", attr
    # an unparseable shortcut does not stop the scan
    htmldoc = BODY.format(
        '<time datetime="nonsense" class="entry-date"></time><time datetime="2010-01-01"></time>'
    )
    assert find_date(htmldoc, original_date=True) == "2010-01-01"


def test_json_ld_over_header_reserve():
    """A less reliable header date must not shadow an explicit JSON-LD date
    (issue #195)."""
    htmlstring = (
        "<html><head>"
        '<meta property="article:modified_time" content="2023-05-20T12:00:00+00:00"/>'
        '<script type="application/ld+json">'
        '{"@context":"https://schema.org","@type":"Article",'
        '"datePublished":"2020-01-15T08:00:00+00:00",'
        '"dateModified":"2023-05-20T12:00:00+00:00"}'
        "</script></head><body><p>text</p></body></html>"
    )
    # the modification date is only a fallback here: JSON-LD has the original one
    assert find_date(htmlstring, original_date=True) == "2020-01-15"
    # the modification date is what was asked for, header result still wins
    assert find_date(htmlstring, original_date=False) == "2023-05-20"

    # without a JSON-LD alternative the header fallback is still used
    assert (
        find_date(
            "<html><head>"
            '<meta property="article:modified_time" content="2023-05-20T12:00:00+00:00"/>'
            "</head><body><p>text</p></body></html>",
            original_date=True,
        )
        == "2023-05-20"
    )


def test_examine_header():
    """The examine_header() wrapper must return the header date, falling back
    to the less reliable "reserve" date when nothing else was found."""
    options = Extractor(False, LATEST_POSSIBLE, MIN_DATE, True)

    # only a reserve date (modification date) is available: it is returned
    tree = load_html(
        "<html><head>"
        '<meta property="article:modified_time" content="2023-05-20T12:00:00+00:00"/>'
        "</head><body><p>text</p></body></html>"
    )
    assert examine_header(tree, options).date() == datetime.date(2023, 5, 20)

    # a proper header date wins over the reserve mechanism
    tree = load_html(
        "<html><head>"
        '<meta property="article:published_time" content="2020-01-15T08:00:00+00:00"/>'
        "</head><body><p>text</p></body></html>"
    )
    assert examine_header(tree, options).date() == datetime.date(2020, 1, 15)

    # no header dates at all
    tree = load_html("<html><head></head><body><p>text</p></body></html>")
    assert examine_header(tree, options) is None


def test_free_text_timezone():
    """Time of day and time zone must be preserved when dates are extracted
    from free text / JSON via regexes (issue #174)."""
    tzformat = "%Y-%m-%d %H:%M:%S%z"

    # JSON-LD datePublished with time and time zone
    jsonld = (
        '<html><head><script type="application/ld+json">'
        '{"@context":"https://schema.org","@type":"Article",'
        '"datePublished":"2024-11-06T08:37:00+05:30"}'
        "</script></head><body><p>text</p></body></html>"
    )
    assert (
        find_date(jsonld, outputformat=tzformat, original_date=True)
        == "2024-11-06 08:37:00+0530"
    )
    # default date-only output stays unchanged
    assert find_date(jsonld, original_date=True) == "2024-11-06"

    # JSON-LD dateModified with time and time zone
    jsonld_mod = (
        '<html><head><script type="application/ld+json">'
        '{"@context":"https://schema.org","@type":"Article",'
        '"dateModified":"2024-11-06T08:37:00+05:30"}'
        "</script></head><body><p>text</p></body></html>"
    )
    assert (
        find_date(jsonld_mod, outputformat=tzformat, original_date=False)
        == "2024-11-06 08:37:00+0530"
    )

    # timestamp found in free text of the body
    freetext = (
        "<html><body><p>Published on 2024-11-06T08:37:00+05:30 "
        "by someone</p></body></html>"
    )
    assert (
        find_date(freetext, outputformat=tzformat, original_date=True)
        == "2024-11-06 08:37:00+0530"
    )
    assert find_date(freetext, original_date=True) == "2024-11-06"


def test_1990s_dates():
    "YEAR_RE's alternation must stay grouped, else a lone year matches and the date is lost."
    for year in (1995, 1999, 2001, 2024):
        jsonld = (
            '<html><head><script type="application/ld+json">'
            f'{{"datePublished":"{year}-03-05T08:37:00"}}'
            "</script></head><body><p>x</p></body></html>"
        )
        assert (
            find_date(jsonld, original_date=True, extensive_search=False)
            == f"{year}-03-05"
        ), year
        body = f"<html><body><p>Published on {year}-03-05T08:37:00</p></body></html>"
        assert find_date(body, extensive_search=False) == f"{year}-03-05", year


def test_fast_mode_bare_date():
    "Fast mode has no search_page fallback, so a bare date is accepted last."
    doc = "<html><body><p>Some text published 2020-05-05 by someone</p></body></html>"
    assert find_date(doc, extensive_search=False) == "2020-05-05"
    # a full timestamp still wins over an earlier bare date
    doc = (
        "<html><body><p>menu 2019-01-01</p>"
        "<p>published 2020-05-05T10:00:00</p></body></html>"
    )
    assert find_date(doc, extensive_search=False) == "2020-05-05"
    # text after a comment is kept
    doc = "<html><body><span>Published on <!-- ts -->2020-05-05</span></body></html>"
    assert find_date(doc, extensive_search=False) == "2020-05-05"
    # unpadded parts, output padded
    for text in ("2020-1-15", "2020-1-15T10:00:00"):
        doc = f"<html><body><p>Posted {text} by someone</p></body></html>"
        assert find_date(doc, extensive_search=False) == "2020-01-15"
    # other unlabelled forms are left to the extensive mode
    for text in ("2021/03/15", "2021.03.15", "20210315", "15.03.2021"):
        doc = f"<html><body><p>Lorem {text} dolor</p></body></html>"
        assert find_date(doc, extensive_search=False) is None, text
    # dates in attributes, comments and script/style are not accepted
    for snippet in (
        '<a href="/theme.css?v=2021-03-04">menu</a>',
        "<!-- 2021-03-04 -->",
        "<style>/* 2021-03-04 */</style><script>var x = '2021-03-04';</script>",
    ):
        doc = f"<html><body>{snippet}<p>no dates in text</p></body></html>"
        assert find_date(doc, extensive_search=False) is None
    # a control character around a script does not raise or drop text
    for body in (
        "<p>2020-05-05</p><script>x</script>\x05 text",
        "<p>text</p><script>x</script>\x05 Published 2020-05-05",
        "<p>t</p> Published 2020-05-05 <script>x</script>\x05",
        "<div>Published 2020-05-05 <script>x</script>\x05</div>",
        "<p>t</p><script>x</script>\x05<script>y</script>\x06 Published 2020-05-05 <style>z</style>\x07",
        "<p>t</p>\x05<script>x</script> Published 2020-05-05",
        "<div>\x05<script>x</script> Published 2020-05-05</div>",
    ):
        doc = f"<html><body>{body}</body></html>"
        for ext in (True, False):
            assert find_date(doc, extensive_search=ext) == "2020-05-05"


def test_russian_month_names():
    "Russian dates in text, as in issue #156."
    for text, expected in (
        ("30 Июля 2015", "2015-07-30"),
        ("Опубликовано: 12 марта 2021", "2021-03-12"),
    ):
        doc = f'<html><body><div class="news-detail"><div class="date">{text}</div><p>Текст новости.</p></div></body></html>'
        for extensive in (True, False):
            assert find_date(doc, extensive_search=extensive) == expected, text


def test_validate():
    """test internal date validation"""

    class NoTimestamp(datetime.datetime):
        "Mimics Windows with naive dates before 1970."

        def timestamp(self):
            raise OSError

    earliest = datetime.datetime(2000, 6, 1)
    assert validate(NoTimestamp(2000, 7, 1), earliest, LATEST_POSSIBLE) is not None
    assert validate(NoTimestamp(2000, 5, 1), earliest, LATEST_POSSIBLE) is None
    # no timestamp for a naive bound in year 1
    year_one = datetime.datetime(1, 1, 1)
    assert validate(datetime.datetime(2000, 7, 1), year_one, LATEST_POSSIBLE)
    assert validate(None, MIN_DATE, LATEST_POSSIBLE) is None
    assert validate(datetime.datetime(1922, 1, 1), MIN_DATE, LATEST_POSSIBLE) is None
    for string, expected in (
        ("2016-01-01", True),
        ("1998-08-08", True),
        ("2001-12-31", True),
        ("1992-07-30", False),
        ("1901-13-98", False),
        ("202-01", False),
        # positional read: trailing content and separators are ignored
        ("2020-01-01-01-01", True),
        ("2020-01-01 12:00:00-01-01", True),
        ("2020/01/01", True),
        ("2020.01.01", True),
        # unpadded parts fall back to strptime
        ("2020-1-15", True),
        ("2020-1-35", False),
    ):
        result = validate_ymd(string, MIN_DATE, LATEST_POSSIBLE)
        assert (result is not None) is expected, string
    day = datetime.datetime(1991, 1, 2)
    for earliest, latest, expected in (
        (datetime.datetime(1990, 1, 1), LATEST_POSSIBLE, True),
        (datetime.datetime(1992, 1, 1), LATEST_POSSIBLE, False),
        (MIN_DATE, datetime.datetime(1990, 1, 1), False),
        (datetime.datetime(1990, 1, 1), datetime.datetime(1995, 1, 1), True),
        (datetime.datetime(1990, 1, 1), datetime.datetime(1990, 12, 31), False),
    ):
        assert (validate(day, earliest, latest) is day) is expected


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="needs time.tzset")
def test_validate_local_timezone(monkeypatch):
    """naive dates are compared with aware bounds independently of the local time zone"""
    day = datetime.datetime(1991, 1, 2)
    utc = datetime.timezone.utc
    try:
        for tz in ("America/New_York", "UTC", "Asia/Tokyo"):
            monkeypatch.setenv("TZ", tz)
            time.tzset()
            for earliest, expected in (
                (datetime.datetime(1991, 1, 1, 23, 0, tzinfo=utc), True),
                (datetime.datetime(1991, 1, 2, 1, 2, tzinfo=utc), False),
            ):
                assert (validate(day, earliest, LATEST_POSSIBLE) is day) is expected, tz
            # a naive bound such as the default max_date stays in local time
            latest = datetime.datetime(1991, 1, 2, 23, 59, 59)
            evening = datetime.datetime(1991, 1, 2, 23, 0).astimezone(utc)
            assert (
                validate(evening, datetime.datetime(1990, 1, 1), latest) is evening
            ), tz
            # mixed bounds: aware min_date, naive end-of-day max_date
            night = datetime.datetime(1991, 1, 2, 20, 0)
            aware_min = datetime.datetime(1990, 1, 1, tzinfo=utc)
            assert validate(night, aware_min, latest) is night, tz
    finally:
        monkeypatch.undo()
        time.tzset()


def test_try_date_expr():
    """test date extraction via external package"""
    assert try_date_expr(None, False, MIN_DATE, LATEST_POSSIBLE) is None
    assert parse("Fri, Sept 1, 2017", extensive=False) is None
    for string in (
        "Friday, September 01, 2017",
        "Fr, 1 Sep 2017 16:27:51 MESZ",
        "Freitag, 01. September 2017",
        "Am 1. September 2017 um 15:36 Uhr schrieb",
        "Fri - September 1 - 2017",
        "1.9.2017",
        "1/9/17",  # assuming MDY format
        "201709011234",
        # README example
        "Fri | September 1 | 2017",
    ):
        assert parse(string) == "2017-09-01", string
    # wrong, and a date range
    for string in ("201", "14:35:10", "12:00 h", "2005-2006"):
        assert parse(string) is None, string
    # Mandarin
    assert parse("发布时间: 2022-02-25 14:34") == "2022-02-25"
    # all-numeric strings without a year are not dates and must not be handed to the
    # slow external parser (used to take ~1s each: a DoS amplifier)
    for junk in ("1.2.3.4.5.6.7.8.9", "13.13.13.13.13.13", "13.13.13.13.99"):
        try_date_expr.cache_clear()
        start = time.perf_counter()
        assert parse(junk) is None
        assert time.perf_counter() - start < 0.5
    # a well-formed YYYYMMDD whose date is out of range is rejected (not returned)
    try_date_expr.cache_clear()
    assert parse("18000101") is None


def test_pick():
    """test the choice among candidate dates"""
    older, newer = datetime.datetime(2018, 2, 1), datetime.datetime(2018, 3, 1)
    newest = Extractor(False, LATEST_POSSIBLE, MIN_DATE, False)
    oldest = Extractor(False, LATEST_POSSIBLE, MIN_DATE, True)
    assert pick([None], newest) is None
    assert pick([None, older, newer], newest) is newer
    assert pick([None, older, newer], oldest) is older
    # wall-clock comparison across naive and aware dates
    aware = datetime.datetime(
        2020, 5, 5, 23, tzinfo=datetime.timezone(datetime.timedelta(hours=-5))
    )
    naive = datetime.datetime(2020, 5, 6, 1)
    assert pick([aware, naive], newest) is naive
    assert pick([aware, naive], oldest) is aware
    # formats that do not parse back keep naive dates and time zones
    tzformat = "%Y-%m-%dT%H:%M:%S%z"
    doc = '<html><body><time datetime="{}">x</time></body></html>'
    assert (
        find_date(doc.format("2020-05-05T23:30:00-05:00"), outputformat=tzformat)
        == "2020-05-05T23:30:00-0500"
    )
    assert (
        find_date(
            doc.format("2018-10-23"), outputformat=tzformat, extensive_search=False
        )
        == "2018-10-23T00:00:00"
    )


def test_candidate_selection():
    """test the algorithm for several candidates"""
    options = Extractor(False, LATEST_POSSIBLE, MIN_DATE, False)
    occurrences = Counter(
        [
            "2016-12-23",
            "2016-12-23",
            "2016-12-23",
            "2016-12-23",
            "2017-08-11",
            "2016-07-12",
            "2017-11-28",
        ]
    )
    assert select_candidate(occurrences, options) == "2017-11-28"
    options = Extractor(False, LATEST_POSSIBLE, MIN_DATE, True)
    assert select_candidate(occurrences, options) == "2016-07-12"
    # taking date present twice, corner case
    options = Extractor(False, LATEST_POSSIBLE, MIN_DATE, False)
    occurrences = Counter(
        ["2016-12-23", "2016-12-23", "2017-08-11", "2017-08-11", "2017-08-11"]
    )
    assert select_candidate(occurrences, options) == "2016-12-23"
    # implausible years are filtered before selection
    for original in (True, False):
        options = Extractor(False, LATEST_POSSIBLE, MIN_DATE, original)
        assert search_pattern(
            "  2116-12-23  2116-12-23  2116-12-23  2017-08-11  2017-08-11  ",
            THREE_LOOSE_PATTERN,
            "ymd",
            options,
        ) == datetime.datetime(2017, 8, 11)
    assert (
        search_pattern(
            " 2020-89-56 1901-89-56 ",
            THREE_LOOSE_PATTERN,
            "ymd",
            options,
        )
        is None
    )
    # an impossible winner is dropped, the selection runs again
    assert search_pattern(
        " 2018-13-27 x 2017-05-04 ",
        THREE_LOOSE_PATTERN,
        "ymd",
        Extractor(False, LATEST_POSSIBLE, MIN_DATE, False),
    ) == datetime.datetime(2017, 5, 4)
    # so is a possible winner outside the time window
    assert search_pattern(
        " 2020-12-25 x 2020-12-25 x 2017-05-04 ",
        THREE_LOOSE_PATTERN,
        "ymd",
        Extractor(False, datetime.datetime(2020, 6, 1), MIN_DATE, False),
    ) == datetime.datetime(2017, 5, 4)
    # the reselection ignores all impossible dates, not only the winner
    assert search_pattern(
        " 2019-13-40  2019-06-01  2019-02-30 " + " 2018-01-01 " * 5,
        THREE_LOOSE_PATTERN,
        "ymd",
        Extractor(False, LATEST_POSSIBLE, MIN_DATE, False),
    ) == datetime.datetime(2018, 1, 1)
    # the year group bounds years, even with an earlier min_date
    options = Extractor(True, LATEST_POSSIBLE, datetime.datetime(1980, 1, 1), False)
    assert search_page("<p>/1985/03/04/ x 1985-03-04 x</p>", options) is None
    # a rejected year does not consume the separator of the next date
    for text in ("<p>/1987/10/09/2019-02-15 x</p>", "<p>x 19870101 20190215 x</p>"):
        assert search_page(text, OPTIONS) == datetime.datetime(2019, 2, 15)


def test_regex_parse():
    """test date extraction using rules and regular expressions"""
    assert regex_parse("3. Dezember 2008") is not None
    assert regex_parse("33. Dezember 2008") is None
    assert regex_parse("3. Dez 2008") is not None
    assert regex_parse("3 dez 2008") is not None
    assert regex_parse("3 Aralık 2008 Çarşamba") is not None
    assert regex_parse("3 Aralık 2008") is not None
    assert regex_parse("Tuesday, March 26th, 2019") is not None
    assert regex_parse("March 26, 2019") is not None
    assert regex_parse("3rd Tuesday in March") is None
    assert regex_parse("Mart 26, 2019") is not None
    assert regex_parse("Salı, Mart 26, 2019") is not None
    assert regex_parse("36/14/2016") is None
    assert regex_parse("January 36 1998") is None
    assert regex_parse("15 août 2017") == datetime.datetime(2017, 8, 15)
    assert regex_parse("15 AOÛT 2017") == datetime.datetime(2017, 8, 15)
    assert regex_parse("1er août 2017") == datetime.datetime(2017, 8, 1)
    # in page elements
    for date, expected in (
        ("15 août 2017", "2017-08-15"),
        ("1er juillet 2017", "2017-07-01"),
    ):
        doc = BODY.format(f'<p class="date">Publié le {date}</p>')
        for extensive in (True, False):
            assert find_date(doc, extensive_search=extensive) == expected, doc
    # leftmost match
    text = (
        "x" * 500 + " 2020 pixels, then 12. Oktober 2019 and March 3, 2021 " + "y" * 500
    )
    assert regex_parse(text) == datetime.datetime(2019, 10, 12)
    assert regex_parse(
        "Mart 26, 2019" + " " * 200 + "1 Mayıs 2020"
    ) == datetime.datetime(2019, 3, 26)
    assert regex_parse("no year here: 3. Dezember") is None
    # overlap with previous year token
    assert regex_parse("Oktober 2020 September 2020") == datetime.datetime(2020, 9, 20)
    for string, expected in (
        ("January 12 1098", None),
        ("01-1998", "1998-01-01"),
        ("13-1998", None),
        ("10.10.98", "1998-10-10"),
        ("12122004", None),
        ("3/14/2016", "2016-03-14"),
        ("20041212", "2004-12-12"),
        ("1212-20-04", None),
        ("2004-12-12", "2004-12-12"),
        ("33.20.2004", None),
        ("12.12.2004", "2004-12-12"),
        ("2019 28 meh", None),
        # regex-based matches
        ("abcd 20041212 efgh", "2004-12-12"),
        ("abcd 2004-2-12 efgh", "2004-02-12"),
        ("abcd 2004-2 efgh", "2004-02-01"),
        ("2020-13-01 x", None),  # impossible Y-M-D
        ("abcd 32. Januar 2020 efgh", None),
        # plausible but impossible dates
        ("February 29 2008", "2008-02-29"),
        ("February 30 2008", None),
        ("XXTag, den 29. Februar 2008", "2008-02-29"),
        ("XXTag, den 30. Februar 2008", None),
        # dateutil must not fill in missing parts from today
        ("1998-01", "1998-01-01"),
        ("1998 Mar", "1998-03-01"),
        ("1998", "1998-01-01"),
    ):
        assert ymd(custom_parse(string, MIN_DATE, LATEST_POSSIBLE)) == expected, string
    # UTC offsets in all ISO forms, standard library time zones on all versions
    for string, hours in (
        ("2020-05-06T10:00:00Z", 0),
        ("2020-05-06T10:00:00.123Z", 0),
        ("2020-05-06T10:00:00+0200", 2),
        ("2020-05-06T10:00-05:00", -5),
    ):
        result = custom_parse(string, MIN_DATE, LATEST_POSSIBLE)
        assert result is not None and result.tzinfo == datetime.timezone(
            datetime.timedelta(hours=hours)
        ), string
        assert type(result.tzinfo) is datetime.timezone, string
    # a full date after max_date is rejected, not read as day 1 of its month
    limit = datetime.datetime(2020, 5, 15)
    for string in ("2020-05-25", "2020-05-25T10:00:00Z", "25.05.2020"):
        assert custom_parse(string, MIN_DATE, limit) is None, string
    assert custom_parse("2020-05", MIN_DATE, limit) == datetime.datetime(2020, 5, 1)
    # so is an impossible full date
    for string in ("31.02.2020", "2020-02-31", "2020-02-30T10:00"):
        assert custom_parse(string, MIN_DATE, LATEST_POSSIBLE) is None, string
    doc = (
        '<html><head><meta property="article:published_time" content="2020-05-14"/>'
        '<meta property="article:modified_time" content="2020-05-16"/></head>'
        "<body></body></html>"
    )
    assert find_date(doc, max_date="2020-05-15") == "2020-05-14"
    late = '<html><body><time datetime="2020-05-25">x</time></body></html>'
    assert find_date(late, max_date="2020-05-15", extensive_search=False) is None
    # for Nones caused by newlines and duplicates
    en_full = "January February March April May June July August September October November December".split()
    en_abbr = "Jan Feb Mar Apr Jun Jul Aug Sep Oct Nov Dec".split()
    de_full = "Januar Jänner Februar Feber März April Mai Juni Juli August September Oktober November Dezember".split()
    tr_full = "Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık".split()
    tr_abbr = "Oca Şub Mar Nis May Haz Tem Ağu Eyl Eki Kas Ara".split()
    # genitive in dates ("12 października"), nominative in month-first formats
    pl_gen = "stycznia lutego marca kwietnia maja czerwca lipca sierpnia września października listopada grudnia".split()
    pl_nom = "Styczeń Luty Marzec Kwiecień Maj Czerwiec Lipiec Sierpień Wrzesień Październik Listopad Grudzień".split()
    # nominative and genitive forms
    ru_full = "январь января февраль февраля март марта апрель апреля май мая июнь июня июль июля август августа сентябрь сентября октябрь октября ноябрь ноября декабрь декабря".split()
    for number, month in enumerate(ru_full, 2):
        expected = datetime.datetime(1998, number // 2, 1)
        assert regex_parse(f"1 {month} 1998") == expected, month
        assert regex_parse(f"1 {month.upper()} 1998") == expected, month
    assert regex_parse("Опубликовано: 12 марта 2021 г.") == datetime.datetime(
        2021, 3, 12
    )
    for month in en_full + en_abbr:
        assert regex_parse(f"{month} 1st, 1998") is not None, month
    for month in de_full + tr_full + tr_abbr + pl_nom:
        assert regex_parse(f"{month} 1, 1998") is not None, month
    assert regex_parse("1. Okt. 1998") is not None
    for month in en_full + en_abbr + de_full + tr_full + tr_abbr + pl_gen + pl_nom:
        assert regex_parse(f"1 {month} 1998") is not None, month
    # dotted/dotless i
    for month, mnum in [("MAYIS", 5), ("KASIM", 11), ("EKİM", 10), ("Mayis", 5)]:
        expected = datetime.datetime(1998, mnum, 1)
        assert regex_parse(f"1 {month} 1998") == expected, month
    # glued month names match, non-month words are skipped
    assert regex_parse("Xjune 5, 2020") == datetime.datetime(2020, 6, 5)
    assert regex_parse("By John SmithMarch 5, 2020") == datetime.datetime(2020, 3, 5)
    assert regex_parse("WednesdayJanuary 5, 2020") == datetime.datetime(2020, 1, 5)
    assert regex_parse("a" * 100000 + "March 5, 2020") == datetime.datetime(2020, 3, 5)
    # a skipped match can overlap the real date
    assert regex_parse("Smith 5 2020 March 2021") == datetime.datetime(2021, 3, 20)
    assert regex_parse("1 apple 2020 5 June 2020") == datetime.datetime(2020, 6, 5)
    assert regex_parse("Top 10 Walmart 2020") is None
    assert regex_parse("31 Tennis 2020 then 5 June 2020") == datetime.datetime(
        2020, 6, 5
    )
    # impossible dates are skipped whole
    assert regex_parse("31 June 2020, 5 July 2020") == datetime.datetime(2020, 7, 5)
    assert regex_parse("Top 100 March 2020, updated 5 April 2020") == datetime.datetime(
        2020, 4, 5
    )
    assert regex_parse("31 June 2020") is None


def test_polish_dates():
    "Polish dates: dateparser misses prefixed ones and fast mode never calls it."
    for text, expected in (
        ("Opublikowano: 12 października 2025", datetime.datetime(2025, 10, 12)),
        ("3 marca 2024 r.", datetime.datetime(2024, 3, 3)),
        ("1 maja 2023", datetime.datetime(2023, 5, 1)),
        ("Data publikacji: 29 lutego 2024", datetime.datetime(2024, 2, 29)),
        ("AKTUALIZACJA: 5 WRZEŚNIA 2024", datetime.datetime(2024, 9, 5)),
        ("10 wrzesnia 2024", datetime.datetime(2024, 9, 10)),
        ("12 pazdziernika 2025", datetime.datetime(2025, 10, 12)),
        ("październik 12, 2025", datetime.datetime(2025, 10, 12)),
        ("15 grudzień 2023", datetime.datetime(2023, 12, 15)),
        # impossible dates, missing day or year as for other languages
        ("31 lutego 2024", None),
        ("29 lutego 2023", None),
        ("12 października", None),
        ("październik 2025", None),
        # no three-letter abbreviations ("lip", "lis", "sie", "sty"): glued words
        # match by suffix, so they would turn names into dates
        ("Philip 5, 2020", None),
        ("Minneapolis 5, 2020", None),
        ("Rosie 5, 2020", None),
        ("Dynasty 3, 2021", None),
    ):
        assert regex_parse(text) == expected, text
    doc = '<html><body><p class="date">{}</p></body></html>'
    for extensive in (True, False):
        assert (
            find_date(
                doc.format("Opublikowano: 12 października 2025"),
                extensive_search=extensive,
            )
            == "2025-10-12"
        ), extensive
    # abbreviations are left to dateparser
    assert find_date(doc.format("12 paź 2025")) == "2025-10-12"


def test_month_names_match_dateparser():
    "Every name in MONTHS is a dateparser month name with the same number."
    known = {}
    for language in ("en", "de", "fr", "id", "pl", "ru", "tr"):
        info = importlib.import_module(
            f"dateparser.data.date_translation_data.{language}"
        ).info
        for number, key in enumerate(MONTH_KEYS, 1):
            for name in (n.strip() for n in info.get(key, [])):
                if len(name) >= 3 and name.isalpha():
                    known[_fold_month_name(name)] = number
    # folding must not collapse two names onto one key
    assert len(MONTH_NUMBERS) == sum(map(len, MONTHS))
    # regex_parse caps glued words at 12 letters
    assert max(map(len, MONTH_NUMBERS)) <= 12
    # unaccented "aout" is absent from dateparser's French data
    assert set(MONTH_NUMBERS) - set(known) <= {"aout"}
    assert not {k: v for k, v in MONTH_NUMBERS.items() if known.get(k, v) != v}


def test_cjk_dates():
    """Chinese, Japanese and Korean year-month-day separators"""
    for text, expected in (
        ("2025年10月12日", "2025-10-12"),
        ("公開日: 2025年1月5日", "2025-01-05"),
        ("发布时间：2025年10月12日 10:30", "2025-10-12"),
        ("게시일: 2025년 10월 12일", "2025-10-12"),
        ("2025년10월12일", "2025-10-12"),
    ):
        assert ymd(custom_parse(text, MIN_DATE, LATEST_POSSIBLE)) == expected
    for text in (
        "2025年13月12日",
        "2025年2月30日",
        "2025年13月",
        "2025年",
        "10月12日",
        # calendar widgets and placeholders
        "2026年10月",
        "2019年12月XX日",
        # an impossible full date is not read as its month
        "2025年2月30日 2025/02",
    ):
        assert custom_parse(text, MIN_DATE, LATEST_POSSIBLE) is None
    for tag in ('p class="date"', "time"):
        doc = f"<html><body><{tag}>公開日: 2025年10月12日</{tag.split()[0]}></body></html>"
        assert find_date(doc, extensive_search=False) == "2025-10-12"
        assert find_date(doc) == "2025-10-12"
    # a placeholder or an archive month does not beat the article date
    for widget in (
        '<span class="date">2019年12月XX日</span>',
        '<ul class="archive"><li>2026年10月</li><li>2026年9月</li></ul>',
    ):
        doc = f"<html><body>{widget}<div>2025年10月12日</div></body></html>"
        assert find_date(doc) == "2025-10-12"


def test_external_date_parser():
    """test external date parser"""
    for string, expected in (
        ("Wednesday, January 1st 2020", datetime.datetime(2020, 1, 1)),
        ("Random text with 2020", None),
        # https://github.com/scrapinghub/dateparser/issues/333
        ("1 January 0001", datetime.datetime(1, 1, 1)),
        ("1 January 1900", datetime.datetime(1900, 1, 1)),
        # https://github.com/scrapinghub/dateparser/issues/685
        ("12345678912 days", None),
        # https://github.com/scrapinghub/dateparser/issues/680
        ("2.2250738585072011e-308", None),
        ("⁰⁴⁵₀₁₂", None),
    ):
        assert external_date_parser(string) == expected, string
    # https://github.com/scrapinghub/dateparser/issues/406
    assert ymd(external_date_parser("2018-04-12 17:20:03.12345678999a")) == "2018-04-12"
    # pure digit strings skip the external parser
    try_date_expr.cache_clear()
    with patch("htmldate.extractors.external_date_parser") as mock_parser:
        assert parse("45025") is None
        mock_parser.assert_not_called()
    assert get_external_parser() is get_external_parser()


def test_external_parser_gate():
    doc = "<html><body>{}</body></html>"
    # non-English day precision
    assert (
        find_date(doc.format("<time>5 de marzo de 2019</time>"), extensive_search=True)
        == "2019-03-05"
    )
    assert (
        find_date(doc.format("<p>3 de mayo de 2019</p>"), extensive_search=True)
        == "2019-05-03"
    )
    for outputformat, expected in (
        ("%Y-%m-%dT%H:%M:%S%z", "2019-03-05T00:00:00"),
        ("%B %d", "March 05"),
    ):
        assert (
            find_date(
                doc.format("<time>5 de marzo de 2019</time>"), outputformat=outputformat
            )
            == expected
        )
    # independent of original_date
    time_elem = doc.format('<time class="updated" datetime="3 мая 2019">x</time>')
    for original in (False, True):
        assert (
            find_date(time_elem, extensive_search=True, original_date=original)
            == "2019-05-03"
        )
    # 2-digit year with any dateparser month name
    for text, expected in (
        ("05 Mar 19", "2019-03-05"),
        ("05 marzo 19", "2019-03-05"),
        ("12 мая 19", "2019-05-12"),
    ):
        assert (
            find_date(doc.format(f'<p class="date">{text}</p>'), extensive_search=True)
            == expected
        ), text
    # year range follows min_date
    assert (
        find_date(
            doc.format('<p class="date">March 5, 1985</p>'),
            extensive_search=True,
            min_date="1980-01-01",
        )
        == "1985-03-05"
    )
    # letterless strings never sent
    try_date_expr.cache_clear()
    with patch("htmldate.extractors.external_date_parser") as mock_parser:
        assert (
            find_date(
                doc.format('<p class="date">(66) 9 8436-0806</p>'),
                extensive_search=True,
            )
            is None
        )
        mock_parser.assert_not_called()


def test_url():
    """test url parameter"""
    doc = BODY.format("<p>Aaa, bbb.</p>")
    for url, expected in (
        ("http://example.com/category/2016/07/12/key-words", "2016-07-12"),
        ("http://example.com/2016/key-words", None),
        ("http://example.com/category/2016/", None),
        # impossible date in the URL
        ("http://example.com/2016/02/30/key-words", None),
        (
            "http://www.kreditwesen.org/widerstand-berlin/2012-11-29/keine-kurzung-bei-der-jugend-klubs-konnen-vorerst-aufatmen-bvv-beschliest-haushaltsplan/",
            "2012-11-29",
        ),
        ("http://www.kreditwesen.org/widerstand-berlin/6666-42-87/", None),
        (
            "https://www.pamelaandersonfoundation.org/news/2019/6/26/dm4wjh7skxerzzw8qa8cklj8xdri5j",
            "2019-06-26",
        ),
    ):
        assert find_date(doc, url=url) == expected, url
    # deferred_url_extractor falls back to the URL date when the page has none
    assert (
        find_date(
            doc,
            url="http://example.com/category/2016/07/12/key-words",
            deferred_url_extractor=True,
        )
        == "2016-07-12"
    )


def test_search_pattern():
    """test pattern search in strings"""
    options = Extractor(True, LATEST_POSSIBLE, MIN_DATE, False)
    pattern = re.compile(r"\D([0-9]{4})[/.-]([0-9]{2})\D")
    assert (
        search_pattern(
            "It happened on the 202.E.19, the day when it all began.",
            pattern,
            "ym",
            options,
        )
        is None
    )
    assert (
        search_pattern(
            "The date is 2002.02.15.",
            pattern,
            "ym",
            options,
        )
        is not None
    )
    assert (
        search_pattern(
            "http://www.url.net/index.html",
            pattern,
            "ym",
            options,
        )
        is None
    )
    assert (
        search_pattern(
            "http://www.url.net/2016/01/index.html",
            pattern,
            "ym",
            options,
        )
        is not None
    )
    #
    pattern = re.compile(r"\D([0-9]{2})[/.-]([0-9]{4})\D")
    assert (
        search_pattern(
            "It happened on the 202.E.19, the day when it all began.",
            pattern,
            "my",
            options,
        )
        is None
    )
    assert (
        search_pattern(
            "It happened on the 15.02.2002, the day when it all began.",
            pattern,
            "my",
            options,
        )
        is not None
    )
    #
    pattern = re.compile(r"\D(2[01][0-9]{2})\D")
    assert (
        search_pattern(
            "It happened in the film 300.",
            pattern,
            "y",
            options,
        )
        is None
    )
    assert (
        search_pattern(
            "It happened in 2002.",
            pattern,
            "y",
            options,
        )
        is not None
    )
    # separator variants add up: 2 against 3 keeps the newer
    assert search_pattern(
        " 01.02.2020 x 01/02/2020 x 05.03.2019 x 05.03.2019 x 05.03.2019 ",
        SELECT_YMD_PATTERN,
        "dmy",
        OPTIONS,
    ) == datetime.datetime(2020, 2, 1)
    # the real patterns with their orders
    orders = dict(PAGE_PATTERNS) | {COPYRIGHT_PATTERN: "y", SIMPLE_PATTERN: "y"}
    for pattern, text, expected in (
        (THREE_PATTERN, "/2019/03/05/", (2019, 3, 5)),
        (THREE_LOOSE_PATTERN, " 2019.03.05 ", (2019, 3, 5)),
        (SELECT_YMD_PATTERN, " 5/3/2019 ", (2019, 3, 5)),
        (DATESTRINGS_PATTERN, " 20190305 ", (2019, 3, 5)),
        (SLASHES_PATTERN, " 5/3/19 ", (2019, 3, 5)),
        (SLASHES_PATTERN, " 05.03.98 ", (1998, 3, 5)),
        (SLASHES_PATTERN, " 00.03.19 ", None),
        (YYYYMM_PATTERN, " 2019/03 ", (2019, 3, 1)),
        (MMYYYY_PATTERN, " 3/2019 ", (2019, 3, 1)),
        (MMYYYY_PATTERN, " 13/2019 ", None),
        (COPYRIGHT_PATTERN, "© 2019 ", (2019, 1, 1)),
        (SIMPLE_PATTERN, " 2019 ", (2019, 1, 1)),
    ):
        result = search_pattern(text, pattern, orders[pattern], OPTIONS)
        assert result == (datetime.datetime(*expected) if expected else None), text


def test_search_page_keys():
    for original, expected in ((False, (2019, 3, 5)), (True, (2020, 1, 1))):
        options = Extractor(True, LATEST_POSSIBLE, MIN_DATE, original)
        # separator variants add up in all patterns: 2 against 3, runner-up wins
        assert search_page(
            "<p> 2019-03-05 x 2019/03/05 x 2020-01-01 x 2020-01-01 x 2020-01-01 </p>",
            options,
        ) == datetime.datetime(*expected)
        # sorted by date, not by the preceding character
        assert search_page("<p>/20190305/ x 20200101 x</p>", options) == (
            datetime.datetime(2019, 3, 5) if original else datetime.datetime(2020, 1, 1)
        )


def test_search_html():
    "Test the pattern search in raw HTML"
    page = "<html><body><p>{}</p></body></html>"
    for text, original, expected in (
        ("The date is 5/2010", False, "2010-05-01"),
        ("The date is 5.5.2010", False, "2010-05-05"),
        ("The date is 11/10/99", False, "1999-10-11"),
        ("The date is 3/3/11", False, "2011-03-03"),
        ("The date is 06.12.06", False, "2006-12-06"),
        ("The timestamp is 20140915D15:23H", False, "2014-09-15"),
        # an impossible day falls through to the year-month pattern
        ("Impossible: 2020-02-30.", False, "2020-02-01"),
        ("It could be 2015-04-30 or 2003-11-24.", True, "2003-11-24"),
        ("It could be 2015-04-30 or 2003-11-24.", False, "2015-04-30"),
        ("It could be 03/03/2077 or 03/03/2013.", False, "2013-03-03"),
        ("It could not be 03/03/2077 or 03/03/1988.", False, None),
        ("© The Web Association 2013.", False, "2013-01-01"),
        ("Next © Copyright 2018", False, "2018-01-01"),
        (" © Company 2014-2019 ", False, "2019-01-01"),
        (
            " &copy; Copyright 1999-2020 Asia Pacific Star. All rights reserved.",
            False,
            "2020-01-01",
        ),
        # a plain YYYY/MM candidate (no copyright) resolves to the first of the month
        ("2010/05", False, "2010-05-01"),
    ):
        options = Extractor(True, LATEST_POSSIBLE, MIN_DATE, original)
        assert ymd(search_page(page.format(text), options)) == expected, text
    options = Extractor(True, LATEST_POSSIBLE, MIN_DATE, False)
    for htmlstring, expected in (
        (
            '<html><head><link xmlns="http://www.w3.org/1999/xhtml"/></head></html>',
            None,
        ),
        (
            '<html><body><link href="//homepagedesigner.telekom.de/.cm4all/res/static/beng-editor/5.1.98/css/deploy.css"/></body></html>',
            None,
        ),
        # a YYYY-MM candidate older than the copyright year is skipped in favour of it
        (
            "<html><body><footer>© 2021 Example.</footer><p>2018/05</p></body></html>",
            "2021-01-01",
        ),
    ):
        assert ymd(search_page(htmlstring, options)) == expected, htmlstring
    # a custom (mid-year) minimum date rejects a same-year but earlier copyright date
    assert (
        search_page(
            "<html><body><footer>© 1995 Example Corp.</footer></body></html>",
            Extractor(True, LATEST_POSSIBLE, datetime.datetime(1995, 6, 1), False),
        )
        is None
    )


def test_copyright_redos():
    "A page repeating a copyright token with no year must not hang (ReDoS guard)."
    options = Extractor(True, LATEST_POSSIBLE, MIN_DATE, False)
    # the unbounded \D* used to backtrack quadratically here (~10s at 8000 tokens)
    payload = "<html><body><footer>" + ("Copyright " * 8000) + "</footer></body></html>"
    start = time.perf_counter()
    assert search_page(payload, options) is None
    # generous threshold: bounded form runs in well under 0.1s, unbounded took ~10s
    assert time.perf_counter() - start < 2.0


def test_idiosyncrasies():
    for text, expected in (
        ("Last updated: 5/5/20", "2020-05-05"),
        # year-first form (4-digit leading group)
        ("Last updated: 2020/05/05", "2020-05-05"),
        ("Last updated: 01/23/2021", "2021-01-23"),
        ("Last updated: 01/23/21", "2021-01-23"),
        ("Last updated: 1/23/21", "2021-01-23"),
        ("Last updated: 23/1/21", "2021-01-23"),
        ("Last updated: 23/01/21", "2021-01-23"),
        ("Last updated: 23/01/2021", "2021-01-23"),
        ("Last updated: 33/23/3033", None),
        ("Published: 5/5/2020", "2020-05-05"),
        ("Published in: 05.05.2020", "2020-05-05"),
        ("Son güncelleme: 5/5/20", "2020-05-05"),
        ("Son güncellenme: 5/5/2020", "2020-05-05"),
        ("Yayımlama tarihi: 05.05.2020", "2020-05-05"),
        ("Son güncelleme tarihi: 5/5/20", "2020-05-05"),
        ("5/5/20 tarihinde güncellendi.", "2020-05-05"),
        ("5/5/20'de güncellendi.", "2020-05-05"),
        ("5/5/2020 tarihinde yayımlandı.", "2020-05-05"),
        ("05.05.2020 tarihinde yayınlandı.", "2020-05-05"),
    ):
        assert find_date(BODY.format(f"<p><em>{text}</em></p>")) == expected, text
    assert find_date(BODY.format("<p>veröffentlicht am 6.12.06</p>")) == "2006-12-06"
    # date-dense document: prefilter cap exhausted, full-scan fallback
    dense = "999.99.99 " * 1500
    assert idiosyncrasies_search(
        dense + "updated: 2021.07.13", OPTIONS
    ) == datetime.datetime(2021, 7, 13)
    assert idiosyncrasies_search(dense, OPTIONS) is None


def test_parser():
    """test argument parsing for the command-line interface"""
    testargs = [
        "-v",
        "--original",
        "-max",
        "2015-12-31",
        "-u",
        "https://www.example.org",
    ]
    args = parse_args(testargs)
    assert args.fast is False
    assert args.original is True
    assert args.verbose is True
    assert args.maxdate == "2015-12-31"
    assert args.URL == "https://www.example.org"
    testargs = ["-min", "2015-12-31"]
    args = parse_args(testargs)
    assert args.fast is False
    assert args.original is False
    assert args.verbose is False
    assert args.mindate == "2015-12-31"
    # version
    f = io.StringIO()
    testargs = ["--version"]
    with pytest.raises(SystemExit) as e, redirect_stdout(f):
        parse_args(testargs)
    assert e.type is SystemExit and e.value.code == 0
    assert re.match(
        r"Htmldate [0-9]\.[0-9]+\.[0-9] - Python [0-9]\.[0-9]+\.[0-9]", f.getvalue()
    )


def test_cli():
    "Test the command-line interface"
    testargs = ["--original"]
    args = parse_args(testargs)

    assert cli_examine(None, args) is None
    for fast in (False, True):
        args.fast = fast
        assert cli_examine(" ", args) is None
        assert cli_examine("0" * int(10e7), args) is None
    args.fast = False
    assert (
        cli_examine(
            '<?xml version="1.0" encoding="utf-8"?><!DOCTYPE html><html lang="en"><head><meta charset="utf-8"/><meta http-equiv="Content-Type" content="text/html; charset=utf-8"/></head><body><p>A</p><p>B</p></body></html>',
            args,
        )
        is None
    )
    assert (
        cli_examine(BODY.format('<span class="entry-date">12. Juli 2016</span>'), args)
        == "2016-07-12"
    )
    for maxdate, expected in (
        (None, "2016-07-12"),
        ("2015-01-01", None),
        ("2017-12-31", "2016-07-12"),
        ("2017-41-41", "2016-07-12"),
    ):
        args.maxdate = maxdate
        assert cli_examine(BODY.format("2016-07-12"), args) == expected, maxdate

    # failed download
    with patch("htmldate.cli.fetch_url", return_value=None):
        # a string code exits with status 1
        with pytest.raises(SystemExit) as err:
            process_args(parse_args(["-u", "https://example.org", "-v"]))
        assert err.value.code == "No data for URL: https://example.org\n"
        with pytest.raises(SystemExit):
            with patch.object(sys, "argv", ["", "-u", "https://example.org"]):
                main()
    # downloaded page without a date, then the same URL from a list
    args = parse_args(["-u", "https://httpbun.com/html"])
    with patch("htmldate.cli.fetch_url", return_value=BODY.format("<p>x</p>")):
        f = io.StringIO()
        with redirect_stdout(f):
            process_args(args)
        assert len(f.getvalue()) == 0
        args.URL = None
        args.inputfile = os.path.join(TEST_DIR, "testlist.txt")
        f = io.StringIO()
        with redirect_stdout(f):
            process_args(args)
    assert f.getvalue() == "https://httpbun.com/html\tNone\n"
    # failed download in batch mode
    with patch("htmldate.cli.fetch_url", return_value=None):
        f = io.StringIO()
        with redirect_stdout(f):
            process_args(args)
    assert f.getvalue() == "https://httpbun.com/html\tNone\n"
    # stdin path: no URL and no input file -> read stdin, write result to stdout
    args = parse_args([])
    stdin_html = (
        '<html><head><meta property="article:published_time" '
        'content="2016-07-12"/></head><body></body></html>'
    )
    f = io.StringIO()
    with patch("sys.stdin", io.StringIO(stdin_html)):
        with redirect_stdout(f):
            process_args(args)
    assert f.getvalue() == "2016-07-12\n"


def test_cli_outputformat():
    "Test -o / --outputformat validation and formatting across CLI modes (#40)."
    assert parse_args([]).outputformat == "%Y-%m-%d"

    # --help must render cleanly with escaped percent signs
    help_out = io.StringIO()
    with redirect_stdout(help_out):
        with pytest.raises(SystemExit) as help_exit:
            parse_args(["--help"])
    assert help_exit.value.code == 0
    assert "default: %Y-%m-%d" in help_out.getvalue()

    doc = BODY.format('<span class="entry-date">12. Juli 2016</span>')
    assert cli_examine(doc, parse_args(["-o", "%Y/%m/%d"])) == "2016/07/12"
    assert cli_examine(doc, parse_args(["--outputformat", "%d.%m.%Y"])) == "12.07.2016"

    # stdin mode
    stdout_buf = io.StringIO()
    with patch("sys.stdin", io.StringIO(doc)):
        with redirect_stdout(stdout_buf):
            process_args(parse_args(["-o", "%d-%m-%Y"]))
    assert stdout_buf.getvalue() == "12-07-2016\n"

    # URL mode and batch file mode
    with patch("htmldate.cli.fetch_url", return_value=doc):
        stdout_buf = io.StringIO()
        with redirect_stdout(stdout_buf):
            process_args(parse_args(["-u", "https://example.org", "-o", "%Y/%m/%d"]))
        assert stdout_buf.getvalue() == "2016/07/12\n"

        stdout_buf = io.StringIO()
        with redirect_stdout(stdout_buf):
            process_args(
                parse_args(
                    [
                        "-i",
                        os.path.join(TEST_DIR, "testlist.txt"),
                        "--outputformat",
                        "%Y.%m.%d",
                    ]
                )
            )
        assert stdout_buf.getvalue() == "https://httpbun.com/html\t2016.07.12\n"

    # invalid format exits before fetching and returns None in cli_examine
    bad_args = parse_args(["-u", "https://example.org", "-o", "invalid"])
    assert cli_examine(doc, bad_args) is None
    with patch("htmldate.cli.fetch_url") as mock_fetch:
        with pytest.raises(SystemExit) as err:
            process_args(bad_args)
    assert err.value.code == "Invalid output format: invalid\n"
    mock_fetch.assert_not_called()


def test_download():
    "The only real download, other network paths are mocked."
    teststring = fetch_url("https://httpbun.com/html")
    assert teststring is not None
    assert cli_examine(teststring, parse_args(["--original"])) is None


def test_encoding_detection():
    """detect_encoding handles the optional cchardet module being absent or unhelpful"""
    assert detect_encoding("öäü encoding test".encode("utf-8")) == ["utf-8"]
    data = "öäü encoding test".encode("latin-1")  # not valid UTF-8
    # cchardet absent (optional dep not installed)
    with patch("htmldate.utils.cchardet_detect", None):
        assert detect_encoding(data)
    # cchardet present but returns no encoding
    with patch("htmldate.utils.cchardet_detect", Mock(return_value={"encoding": None})):
        assert detect_encoding(data)


def test_decode_file():
    assert decode_file("öäü") == "öäü"
    # utf-8 decodes directly, without detection
    with patch("htmldate.utils.detect_encoding") as detect:
        assert decode_file("öäü".encode("utf-8")) == "öäü"
    detect.assert_not_called()
    # long enough for charset_normalizer alone (cchardet is optional)
    text = "Grüße aus München, schöne Äpfel und Öl. " * 5
    assert decode_file(text.encode("latin-1")) == text
    # unknown or wrong guesses fall back to a lossy utf-8 decoding
    with patch("htmldate.utils.detect_encoding", return_value=["unknown", "ascii"]):
        assert decode_file("öäü".encode("latin-1")) == "�" * 3


def test_lazy_dateparser():
    code = "import sys, htmldate; assert 'dateparser' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], check=True)


def test_fetch_url_errors():
    """fetch_url error branches (mocked, no network)"""
    with patch("htmldate.utils.HTTP_POOL.request", side_effect=OSError("refused")):
        assert fetch_url("https://example.org") is None
    # non-200 response
    with patch(
        "htmldate.utils.HTTP_POOL.request", return_value=Mock(status=404, data=b"x")
    ):
        assert fetch_url("https://example.org") is None
    # 200 but the body is not a usable document
    with patch(
        "htmldate.utils.HTTP_POOL.request", return_value=Mock(status=200, data=b"")
    ):
        assert fetch_url("https://example.org") is None
    # a URL input that cannot be fetched raises in load_html
    with patch("htmldate.utils.fetch_url", return_value=None):
        with pytest.raises(ValueError):
            load_html("http://example.org/page")


def test_deferred():
    "Test deferred extraction"
    htmlstring = """<html><head>
    <link rel="canonical" href="https://example.org/2017/08/30/this.html"/>
    <meta property="og:published_time" content="2017-09-01"/>
    </head><body></body></html>"""
    assert find_date(htmlstring, deferred_url_extractor=True) == "2017-09-01"
    assert find_date(htmlstring, deferred_url_extractor=False) == "2017-08-30"


@pytest.mark.parametrize(
    "markup",
    [
        '<meta property="article:published_time" content="2025-09-30T17-54-24">',
        '<time datetime="2025-09-30T17-54-24">30 Sep</time>',
    ],
)
def test_dateutil_offset_out_of_range(markup):
    "A time read as a UTC offset of a day or more is no date with a time zone."
    doc = f"<html><head></head><body>{markup}<p>text</p></body></html>"
    assert find_date(doc) == "2025-09-30"
    assert find_date(doc, outputformat="%Y-%m-%dT%H:%M:%S%z") == "2025-09-30T00:00:00"


def test_external_parser_end_of_local_day():
    "A time later on the given day is not in the future, the next day is."
    parser = get_external_parser(datetime.date(2026, 9, 26))
    assert parser.get_date_data("26th Sep 26, 11:00pm")["date_obj"].year == 2026
    assert parser.get_date_data("27th Sep 26, 6:00am")["date_obj"].year == 1926


def test_discard_nav_menus():
    "Dates of the stories listed in a navigation menu are not the page's date."
    menu = (
        '<header><nav><ul><li><a href="/other">Other story</a>'
        '<span class="date">23 October 2026</span></li></ul></nav></header>'
    )
    doc = (
        f"<html><body>{menu}<h1>Title</h1>"
        '<div class="article-byline"><span class="date">6 February 2026</span></div>'
        "<p>text</p></body></html>"
    )
    for extensive in (True, False):
        assert find_date(doc, extensive_search=extensive) == "2026-02-06"
    # a menu date alone is not taken
    doc = f"<html><body>{menu}<h1>Title</h1><p>text</p></body></html>"
    assert find_date(doc, extensive_search=False) is None
    # nor a <time> element of the menu, read later in the search
    menu = (
        '<header><nav><ul><li><a href="/other">Other story</a>'
        '<time datetime="2026-10-23T08:00:00">23 Oct</time></li></ul></nav></header>'
    )
    doc = f"<html><body>{menu}<h1>Title</h1><p>Published 2026-02-06</p></body></html>"
    for extensive in (True, False):
        assert find_date(doc, extensive_search=extensive) == "2026-02-06"


def test_discard_site_headers():
    "A site header with today's date outside <main> is not the page's date."
    site = (
        '<header class="site-header"><a href="/">Home</a>'
        '<span class="date">23 October 2026</span></header>'
    )
    byline = (
        '<div class="article-byline"><span class="date">6 February 2026</span></div>'
    )
    doc = f"<html><body>{site}<main><h1>Title</h1>{byline}<p>text</p></main></body></html>"
    for extensive in (True, False):
        assert find_date(doc, extensive_search=extensive) == "2026-02-06"
    # the header of the post itself and a header holding the page title stay
    for doc in (
        f"<html><body><article><header>{byline}</header><p>text</p></article></body></html>",
        f"<html><body><header><h1>Title</h1>{byline}</header><p>text</p></body></html>",
    ):
        assert find_date(doc, extensive_search=False) == "2026-02-06"


TZ_FORMAT = "%Y-%m-%dT%H:%M:%S%z"


@pytest.mark.parametrize(
    "body",
    [
        '<div class="date">Published <time itemprop="datePublished" '
        + 'datetime="2026-10-14T15:35:07+11:00">Oct 14, 2026</time></div>',
        '<span class="posted-on"><time class="entry-date" '
        + 'datetime="2026-10-14T15:35:07+11:00">14/10/2026</time></span>',
    ],
)
def test_date_text_vs_time_datetime(body):
    "A date in the text must not hide the time of day of a <time> of the same day."
    doc = f"<html><body>{body}<p>text</p></body></html>"
    for extensive in (True, False):
        assert (
            find_date(
                doc,
                outputformat=TZ_FORMAT,
                original_date=True,
                extensive_search=extensive,
            )
            == "2026-10-14T15:35:07+1100"
        )
    assert find_date(doc, original_date=True) == "2026-10-14"
    assert (
        find_date(doc, outputformat="%Y-%m-%d %H:%M %Z", original_date=True)
        == "2026-10-14 15:35 UTC+11:00"
    )
    # never another day, nothing to gain from a <time> without time of day,
    # nor from a <time> outside the element
    for other in (
        doc.replace('datetime="2026-10-14', 'datetime="2026-10-12'),
        doc.replace("T15:35:07+11:00", ""),
        '<html><body><span class="posted-on">14/10/2026</span><p>text</p>'
        + '<time datetime="2026-10-14T15:35:07+11:00">14 Oct</time></body></html>',
    ):
        assert (
            find_date(other, outputformat=TZ_FORMAT, original_date=True)
            == "2026-10-14T00:00:00"
        )


@pytest.mark.parametrize(
    "timed",
    [
        '<script type="application/ld+json">'
        + '{"@type":"NewsArticle","datePublished":"2020-08-16T23:40:47Z"}</script>',
        '<meta property="article:published_time" content="2020-08-16T23:40:47Z"/>',
        '<meta itemprop="datePublished" content="2020-08-16T23:40:47Z"/>',
    ],
)
def test_header_date_only_vs_timestamp(timed):
    "A date without time of day must not hide a timestamp of the same day."
    for dateonly in (
        '<meta name="pdate" content="20200816"/>',
        '<meta property="article:published_time" content="2020-08-16"/>',
    ):
        doc = f"<html><head>{dateonly}{timed}</head><body><p>text</p></body></html>"
        for extensive in (True, False):
            assert (
                find_date(
                    doc,
                    outputformat=TZ_FORMAT,
                    original_date=True,
                    extensive_search=extensive,
                )
                == "2020-08-16T23:40:47+0000"
            )
        assert find_date(doc, original_date=True) == "2020-08-16"
        assert (
            find_date(doc, outputformat="%Y-%m-%d %H:%M %Z", original_date=True)
            == "2020-08-16 23:40 UTC"
        )
        # never another day
        doc = doc.replace("2020-08-16T23", "2020-08-17T01")
        assert (
            find_date(doc, outputformat=TZ_FORMAT, original_date=True)
            == "2020-08-16T00:00:00"
        )


@pytest.mark.parametrize(
    "text, expected",
    [
        # the 52 character cut falls inside the day: "2019-07-1|5"
        ("Written by Jane Doe, senior correspondent, 2019-07-15", "2019-07-15"),
        # same, with a timestamp following the date
        (
            "Written by Jane Doe, senior correspondent, 2019-07-15T10:00:00",
            "2019-07-15",
        ),
        # the cut falls right before the day: "2019-07-|15"
        ("Written by Jane Doe, senior correspondents, 2019-07-15", "2019-07-15"),
        # short control text, no cut
        ("Published 2019-07-15", "2019-07-15"),
        # text without spaces, the cut falls inside the words after the date
        (
            "发布时间：2019年7月15日来源新华社记者报道今日我国多个地区迎来"
            + "新一轮降雨天气过程气象部门提醒公众注意出行安全",
            "2019-07-15",
        ),
    ],
)
@pytest.mark.parametrize("extensive", [False, True])
def test_segment_cut_keeps_date(text, expected, extensive):
    "A date straddling the maximum segment length is not truncated."
    doc = f'<html><body><div class="date">{text}</div></body></html>'
    assert find_date(doc, extensive_search=extensive) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        # half a date is discarded, not read as "2019-07-1"
        ("Written by Jane Doe, senior correspondent, 2019-07-15", None),
        ("Written by Jane Doe, senior correspondents, 2019-07-15", None),
        # the cut falls inside the time, the full date is kept
        (
            "Written by Jane Doe, senior editor, 2019-07-15T10:00:00+02:00",
            datetime.datetime(2019, 7, 15),
        ),
        (
            "Written by Jane Doe, senior editors, 2019-07-15T10:00:00+02:00",
            datetime.datetime(2019, 7, 15),
        ),
        # the cut falls right before or after the date/time separator
        (
            "Written by Jane Doe, the senior editors, 2019-07-15T10:00:00",
            datetime.datetime(2019, 7, 15),
        ),
        (
            "Written by Jane Doe, senior correspondent 2019-07-15T10:00:00",
            datetime.datetime(2019, 7, 15),
        ),
        # the date ends right at the cut, followed by punctuation
        (
            "Written by Jane Doe, senior correspondent 2019-07-15, updated",
            datetime.datetime(2019, 7, 15),
        ),
        (
            "Written by Jane Doe, senior correspondent 2019-07-15. Updated",
            datetime.datetime(2019, 7, 15),
        ),
        # the cut falls inside the second date of a range
        (
            "Written by Jane Doe, senior editor 2019-07-15–2019-07-16",
            datetime.datetime(2019, 7, 15),
        ),
        # no break before the cut date, it is not read as "2019-07-1"
        ("x" * 43 + "2019-07-15", None),
    ],
)
def test_segment_cut_try_date_expr(text, expected):
    "The segment parser never reads a date cut at the maximum segment length."
    assert try_date_expr(text, False, MIN_DATE, LATEST_POSSIBLE) == expected


def test_headline_dateline():
    "A short line right before or after the headline gives the date of the page."
    related = '<a href="/other"><div>April 6th, 2025</div></a>'
    for markup in (
        "<div>October 19th, 2025</div><h1>Title</h1>",
        "<h1>Title</h1><p>19 October 2025 | News</p>",
        # the year in inline markup belongs to the same line
        "<div>October 19th, <span>2025</span></div><h1>Title</h1>",
        "<h1>Title</h1><p>19 October <span>2025</span></p>",
        # a header holding the h1: the date's own element is the line
        "<header><a>Home</a> › <span>19.10.25</span> <h1>Title</h1></header>",
        # a short date in a row with a long sibling
        (
            "<h1>Title</h1><section><em>📅 October 19, 2025</em> <em>🔖 Politics, Economy, "
            "Elections, Parliament, Government, Budget, Taxes, Health, Education, "
            "Housing, Climate, Energy, Transport, Defence</em></section>"
        ),
        # a date glued to the next inline text
        "<h1>Title</h1><section><b>19.10.2025</b><b>175 Min.</b></section>",
    ):
        doc = f"<html><body><main>{markup}<p>text</p>{related}</main></body></html>"
        for extensive in (True, False):
            assert find_date(doc, extensive_search=extensive) == "2025-10-19"
    # not the first sentence of the text
    doc = (
        "<html><body><h1>Title</h1><p>On March 11, 2020, the World Health "
        "Organization declared a pandemic.</p></body></html>"
    )
    assert find_date(doc, extensive_search=False) is None
    # the whole line is measured, not only its text up to inline markup
    doc = (
        "<html><body><h1>Title</h1><p>On March 11, 2020, <em>the World Health "
        "Organization</em> declared a pandemic.</p></body></html>"
    )
    assert find_date(doc, extensive_search=False) is None


@pytest.mark.parametrize(
    "line",
    [
        "<li>发布时间：<span>2026-09-22 04:07</span></li>",
        "<li>发布时间：2026-09-22 04:07</li>",
        "<p>Published <span>2026-09-22 04:07</span></p>",
    ],
)
def test_headline_dateline_time(line):
    "A line next to the headline with a label before its date keeps the time of day."
    doc = (
        f"<html><body><main><h1>Title</h1><ul>{line}</ul>"
        "<p>Some text of the story here.</p></main></body></html>"
    )
    for extensive in (True, False):
        assert (
            find_date(doc, outputformat="%Y-%m-%d %H:%M", extensive_search=extensive)
            == "2026-09-22 04:07"
        )


def test_headline_dateline_after_timestamps():
    "A full timestamp elsewhere on the page wins over the date-only line next to the headline."
    doc = (
        "<html><body><main><div>October 19th, 2025</div><h1>Title</h1><p>text</p>"
        "<p>Posted 2025-10-19 10:30:00</p></main></body></html>"
    )
    for extensive in (True, False):
        assert (
            find_date(doc, outputformat="%Y-%m-%d %H:%M", extensive_search=extensive)
            == "2025-10-19 10:30"
        )


def test_headline_dateline_many_headlines():
    "A dated title is still read on a page with many headlines."
    headlines = "<h1>Headline</h1><p>Some text here</p>" * 600
    doc = (
        "<html><head><title>Storm hits coast, 19 October 2025</title></head>"
        f"<body>{headlines}</body></html>"
    )
    assert find_date(doc, extensive_search=False) == "2025-10-19"


@pytest.mark.parametrize(
    "value,expected",
    [
        ("2019-12-30T05:03-0500", "2019-12-30T05:03:00-0500"),
        ("2019-12-30T05:03Z", "2019-12-30T05:03:00+0000"),
        ("2019-12-30 05:03:07 +0100", "2019-12-30T05:03:07+0100"),
        ("2019-12-30T05:03:07+05", "2019-12-30T05:03:07+0500"),
        ("2019-12-30T05:03:07,123+01:00", "2019-12-30T05:03:07+0100"),
        ("2019-12-30T05:03:07 GMT", "2019-12-30T05:03:07+0000"),
        # not readable as a whole: the date and ISO time of day as before
        ("2019-12-30 05:03:07Europe\\/Berlin", "2019-12-30T05:03:07"),
    ],
)
def test_json_ld_whole_date_value(value, expected):
    "The whole JSON-LD value is read, not only the part the time pattern knows."
    for key, original in (("datePublished", True), ("dateModified", False)):
        doc = (
            '<html><head><script type="application/ld+json">'
            f'{{"@type": "NewsArticle", "{key}": "{value}"}}'
            "</script></head><body></body></html>"
        )
        assert (
            find_date(doc, outputformat="%Y-%m-%dT%H:%M:%S%z", original_date=original)
            == expected
        )
        assert find_date(doc, original_date=original) == "2019-12-30"


@pytest.mark.parametrize("separator", [" : ", ":  ", "\t:\r\n    "])
def test_json_ld_date_separator(separator):
    "JSON whitespace on either side of the colon does not change the dates."
    doc = (
        '<html><head><script type="application/ld+json">'
        '{"@type":"NewsArticle",'
        f'"datePublished"{separator}"2019-12-30",'
        f'"dateModified"{separator}"2020-01-02"}}'
        "</script></head><body></body></html>"
    )
    assert find_date(doc, original_date=True, extensive_search=False) == "2019-12-30"
    assert find_date(doc, original_date=False, extensive_search=False) == "2020-01-02"


def test_json_ld_unclosed_date_value():
    "A JSON-LD date value without its closing quote is still read, its long rest is not parsed."
    rest = "lorem ipsum dolor sit amet " * 4000
    tree = html.fromstring(
        '<html><head><script type="application/ld+json">'
        f'{{"@type": "NewsArticle", "datePublished": "2019-12-30T05:03:07 {rest}'
        "</script></head><body></body></html>"
    )
    with patch("htmldate.extractors.parse_timestamp", wraps=parse_timestamp) as parser:
        assert json_search(tree, OPTIONS) == datetime.datetime(2019, 12, 30, 5, 3, 7)
    # the date and its time are parsed, never the long rest
    parsed = [call.args[0] for call in parser.call_args_list]
    assert parsed and all("lorem" not in value for value in parsed)


@pytest.mark.parametrize(
    "value,kwargs,expected",
    [
        # same-day timestamp after min_date must not be rejected on midnight
        (
            "2020-05-10T15:00:00",
            {"min_date": "2020-05-10T12:00:00"},
            "2020-05-10 15:00:00",
        ),
        (
            "2020-05-10 15:00:00 +0100",
            {"min_date": "2020-05-10T12:00:00+00:00"},
            "2020-05-10 15:00:00",
        ),
        # a time past max_date or an unparseable time falls back to the calendar date
        (
            "2020-05-10T15:00:00",
            {"max_date": "2020-05-10T12:00:00"},
            "2020-05-10 00:00:00",
        ),
        (
            "2020-05-10 15:00:00 +0000",
            {"max_date": "2020-05-10T12:00:00+00:00"},
            "2020-05-10 00:00:00",
        ),
        (
            "2020-05-10T99:99:99",
            {"max_date": "2020-05-10T12:00:00"},
            "2020-05-10 00:00:00",
        ),
    ],
)
def test_pattern_search_timestamp_bounds(value, kwargs, expected):
    "pattern_search validates the parsed timestamp against min_date and max_date."
    doc = (
        '<html><head><script type="application/ld+json">'
        f'{{"@type": "NewsArticle", "datePublished": "{value}"}}'
        "</script></head><body></body></html>"
    )
    assert (
        find_date(
            doc,
            original_date=True,
            extensive_search=False,
            outputformat="%Y-%m-%d %H:%M:%S",
            **kwargs,
        )
        == expected
    )
    # TIMESTAMP_PATTERN rescue path on a body timestamp
    body = f"<html><body><span>{value}</span></body></html>"
    if " " not in value:
        assert (
            find_date(
                body,
                extensive_search=False,
                outputformat="%Y-%m-%d %H:%M:%S",
                **kwargs,
            )
            == expected
        )
