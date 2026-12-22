:description: Fast and robust publication dates from web pages, with Python and on the command line. Htmldate reads the URL, the metadata, the page structure and the text.
:cover: https://raw.githubusercontent.com/adbar/htmldate/master/docs/htmldate-social.jpg

Htmldate: Find the Publication Date of Web Pages
================================================

.. image:: https://img.shields.io/pypi/v/htmldate.svg
    :target: https://pypi.org/project/htmldate/
    :alt: Python package

.. image:: https://img.shields.io/pypi/pyversions/htmldate.svg
    :target: https://pypi.org/project/htmldate/
    :alt: Python versions

.. image:: https://img.shields.io/codecov/c/github/adbar/htmldate.svg
    :target: https://app.codecov.io/gh/adbar/htmldate
    :alt: Code Coverage

.. image:: https://static.pepy.tech/badge/htmldate/month
    :target: https://pepy.tech/projects/htmldate
    :alt: Downloads

.. image:: https://img.shields.io/badge/JOSS-10.21105%2Fjoss.02439-brightgreen
   :target: https://doi.org/10.21105/joss.02439
   :alt: JOSS article reference DOI: 10.21105/joss.02439

|

Find **original and updated publication dates** of web pages.
The URL and the server response are often not enough.
Htmldate reads the page itself: its metadata, structure and text.
It works in Python and on the command line, from the download to the formatted date.

The package is used in production on millions of documents and integrated into
`thousands of projects <https://github.com/adbar/htmldate/network/dependents>`_.


In a nutshell
-------------

With Python:

.. code-block:: python

    >>> from htmldate import find_date
    >>> url = 'https://www.gov.uk/government/publications/open-standards-principles'
    >>> find_date(url)
    '2018-04-05' # may change
    >>> find_date(url, original_date=True)
    '2013-04-09'

On the command line:

.. code-block:: bash

    $ htmldate -u https://www.gov.uk/government/publications/open-standards-principles
    2018-04-05
    $ htmldate --original -u https://www.gov.uk/government/publications/open-standards-principles
    2013-04-09

.. raw:: html

    <iframe src="https://www.youtube-nocookie.com/embed/VndpV9iZvIg" title="Find the Publication Date of Any Web Page with htmldate" style="display: block; margin: 0 auto; width: 75%; min-width: min(356px, 100%); aspect-ratio: 16 / 9; border: 0;" allow="encrypted-media; picture-in-picture" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe>

`Watch the video on YouTube <https://www.youtube.com/watch?v=VndpV9iZvIg>`_


Features
--------

-  Input: URLs, HTML as a string or as bytes, or a parsed ``lxml`` tree, and batch processing on the command line
-  Output: any date format in Python, `ISO 8601 YMD <https://en.wikipedia.org/wiki/ISO_8601>`_ by default
-  Detection of both original and updated dates
-  Multilingual, robust and efficient


How it works
~~~~~~~~~~~~

``htmldate`` examines markup and text, from the most to the least reliable sources, and stops at the first valid date:

1. **URL**: a complete date in the URL, given with the ``url`` parameter or found in the canonical link
2. **Header markup**: ``meta`` elements, including `Open Graph protocol <https://ogp.me/>`_ attributes and a large number of CMS idiosyncrasies, then JSON-LD structured data
3. **Document structure**: ``abbr`` elements, elements whose class, id or itemprop suggest a date (e.g. ``entry-date`` or ``byline``), the title and ``h1`` headings, then ``time`` elements
4. **Patterns in the code**: timestamps, dates in image file names and CMS-specific expressions, then the short lines right before and after the ``h1`` heading, such as a dateline or a byline
5. **Text**: in ``extensive`` mode, all text segments are parsed and a disambiguation algorithm determines the most probable date, with copyright and year mentions as a last resort. The ``fast`` mode only accepts an ISO date such as ``2021-03-15`` at this stage

Each date is checked for plausibility, within the bounds set by ``min_date`` and ``max_date``.
The library prefers either the last update (the default) or the original publication date, and outputs it in the desired format.

Markup-based extraction is multilingual by nature.
Text-based extraction covers the languages listed under :ref:`modes` on the options page.


Installation
------------

Htmldate is tested on Linux, macOS and Windows.
It is compatible with Python 3.10 and later, and can be installed from `PyPI <https://pypi.org/project/htmldate/>`_ with ``pip``:

.. code-block:: bash

    $ pip install htmldate
    $ pip install --upgrade htmldate # to make sure you have the latest version
    $ pip install git+https://github.com/adbar/htmldate.git # latest available code

The ``speed`` extra adds ``faust-cchardet`` for faster encoding detection.
It may not work on all platforms and has thus been singled out, although installation is recommended:

.. code-block:: bash

    $ pip install "htmldate[speed]"

The original ``cchardet`` package is also detected if it is installed.

The last version to support Python 3.6 and 3.7 is ``htmldate==1.8.1``.
For Python 3.8 and 3.9, use the ``1.9.x`` series.

The changes in each version are listed in the `changelog <https://github.com/adbar/htmldate/blob/master/CHANGELOG.md>`_.


On the command line
-------------------

The ``htmldate`` command downloads a URL given with ``-u``, or reads HTML from standard input:

.. code-block:: bash

    $ wget -qO- "https://www.gov.uk/government/publications/open-standards-principles" | htmldate
    2018-04-05

Dates are written in ``YYYY-MM-DD`` format.
For usage instructions see ``htmldate -h``:

.. code-block:: bash

    $ htmldate --help
    usage: htmldate [-h] [-f] [-i INPUTFILE] [--original] [-min MINDATE]
                    [-max MAXDATE] [-u URL] [-v] [--version]

    options:
      -h, --help            show this help message and exit
      -f, --fast            fast mode: disable extensive search
      -i, --inputfile INPUTFILE
                            name of input file for batch processing (similar to
                            wget -i)
      --original            original date prioritized
      -min, --mindate MINDATE
                            earliest acceptable date (ISO 8601 YMD)
      -max, --maxdate MAXDATE
                            latest acceptable date (ISO 8601 YMD)
      -u, --URL URL         custom URL download
      -v, --verbose         increase output verbosity
      --version             show version information and exit


The batch mode ``-i`` takes one URL per line as input and returns one result per line in tab-separated format:

.. code-block:: bash

    $ htmldate --fast -i list-of-urls.txt
    https://www.gov.uk/government/publications/open-standards-principles	2018-04-05
    https://httpbun.com/html	None


Documentation
-------------

``find_date`` is the only function needed in Python.

- :doc:`options`: every parameter with examples, input types, errors and logging
- :doc:`corefunctions`: signatures of ``find_date`` and its helpers
- :doc:`evaluation`: benchmark against other date extraction packages
- :doc:`used-by`: institutions, software and research using htmldate, and how to cite it


Known caveats
-------------

If only the year or the month is found, the result is padded to the first day of the year or month, see :ref:`output-format`.

Some pages hold no date at all:

.. code-block:: python

    >>> from htmldate import find_date
    >>> find_date('https://example.com')
    >>>

For such pages, the :doc:`evaluation page <evaluation>` lists further tools.


License
-------

This package is distributed under the `Apache 2.0 license <https://www.apache.org/licenses/LICENSE-2.0.html>`_.

Versions prior to v1.8.0 are under GPLv3+ license.


Context and contributions
-------------------------

Initially launched to create text databases for research purposes
at the Berlin-Brandenburg Academy of Sciences (DWDS and ZDL units),
this project continues to be maintained but its future development
depends on community support.

**If you value this software or depend on it for your product, consider
sponsoring it and contributing to its codebase**. Your support
`on GitHub <https://github.com/sponsors/adbar>`_ or `ko-fi.com <https://ko-fi.com/adbarbaresi>`_
will help maintain and enhance this package.
Visit the `Contributing page <https://github.com/adbar/htmldate/blob/master/CONTRIBUTING.md>`_
for more information.

Reach out via the software repository or the `contact page
<https://adrien.barbaresi.eu/>`_ for inquiries, collaborations, or feedback.

To reference htmldate in a publication, see :ref:`cite`.


.. toctree::
   :hidden:

   options
   corefunctions
   evaluation
   used-by
