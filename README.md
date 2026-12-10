# Htmldate: Find the Publication Date of Web Pages

[![Python package](https://img.shields.io/pypi/v/htmldate.svg)](https://pypi.python.org/pypi/htmldate)
[![Python versions](https://img.shields.io/pypi/pyversions/htmldate.svg)](https://pypi.python.org/pypi/htmldate)
[![Documentation Status](https://readthedocs.org/projects/htmldate/badge/?version=latest)](https://htmldate.readthedocs.org/en/latest/?badge=latest)
[![Code Coverage](https://img.shields.io/codecov/c/github/adbar/htmldate.svg)](https://codecov.io/gh/adbar/htmldate)
[![Downloads](https://static.pepy.tech/badge/htmldate/month)](https://pepy.tech/project/htmldate)
[![JOSS article reference DOI: 10.21105/joss.02439](https://img.shields.io/badge/JOSS-10.21105%2Fjoss.02439-brightgreen)](https://doi.org/10.21105/joss.02439)

<br/>

<img src="https://raw.githubusercontent.com/adbar/htmldate/master/docs/htmldate-logo.png" alt="Htmldate Logo" align="center" width="60%"/>

<br/>

Find **original and updated publication dates** of any web page.
It is often not possible to do it using just the URL or the server response.

**On the command-line or with Python**, all the steps needed from web page
download to HTML parsing, scraping, and text analysis are included.

The package is used in production on millions of documents and integrated into
[thousands of projects](https://github.com/adbar/htmldate/network/dependents).

<p align="center">
  <a href="https://youtu.be/VndpV9iZvIg"><img alt="Find the Publication Date of Any Web Page with htmldate (video)" src="https://img.youtube.com/vi/VndpV9iZvIg/maxresdefault.jpg" width="75%"></a>
</p>


## In a nutshell

<br/>

<img src="https://raw.githubusercontent.com/adbar/htmldate/master/docs/htmldate-demo.png" alt="Demo: htmldate in Python and on the command-line" align="center" width="80%"/>

<br/>

### With Python

``` python
>>> from htmldate import find_date
>>> find_date('https://www.gov.uk/government/publications/open-standards-principles')
'2018-04-05'
>>> find_date('https://www.gov.uk/government/publications/open-standards-principles', original_date=True)
'2013-04-09'
```

### On the command-line

``` bash
$ htmldate -u https://www.gov.uk/government/publications/open-standards-principles
2018-04-05
$ htmldate --original -u https://www.gov.uk/government/publications/open-standards-principles
2013-04-09
```

## Features

-   Flexible input: URLs, HTML files, or HTML trees can be used as input
    (including batch processing).
-   Customizable output: Any date format (defaults to [ISO 8601
    YMD](https://en.wikipedia.org/wiki/ISO_8601)).
-   Detection of both original and updated dates.
-   Multilingual.
-   Compatible with Python 3.10 and later.

### How it works

Htmldate examines markup and text, from the most to the least reliable
sources, and stops at the first valid date:

1.  **URL**: a complete date in the URL or in the canonical link
2.  **Header markup**: `meta` elements, including [Open Graph
    protocol](https://ogp.me/) attributes, then JSON-LD structured data
3.  **Document structure**: `abbr` elements, elements whose attributes
    suggest a date (e.g. `entry-date`), titles and `h1` headings, then
    `time` elements
4.  **Patterns in the code**: timestamps, image file names and
    CMS-specific expressions, then the short lines right before and
    after the `h1` heading, such as a dateline or a byline
5.  **Text**: in `extensive` mode all potential dates are collected and
    a disambiguation algorithm determines the best one. The `fast` mode
    only accepts an ISO date such as `2021-03-15`

Finally, the output is validated and converted to the chosen format.

## Performance

1000 web pages containing identifiable dates (as of 2026-10-01 on Python 3.13)

| Python Package | Precision | Recall | Accuracy | F-Score | Time |
| -------------- | --------- | ------ | -------- | ------- | ---- |
| articleDateExtractor 0.20 | 0.846 | 0.745 | 0.656 | 0.792 | 6.4x |
| date_guesser 2.1.4 | 0.832 | 0.611 | 0.544 | 0.705 | 20x |
| goose3 3.1.22 | **0.930** | 0.569 | 0.546 | 0.706 | 26x |
| htmldate\[all\] 1.11.0 (fast) | 0.924 | 0.929 | 0.863 | 0.926 | **1x** |
| htmldate\[all\] 1.11.0 (extensive) | 0.908 | **0.993** | **0.903** | **0.949** | 1.8x |
| newspaper4k 0.9.6 | 0.912 | 0.728 | 0.680 | 0.810 | 4.3x |
| news-please 1.6.16 | 0.845 | 0.778 | 0.681 | 0.810 | 52x |

For the complete results and explanations see [evaluation
page](https://htmldate.readthedocs.io/en/latest/evaluation.html).

## Installation

Htmldate is tested on Linux, macOS and Windows systems, it is compatible
with Python 3.10 upwards. It can notably be installed with `pip` (`pip3`
where applicable) from the PyPI package repository:

-   `pip install htmldate`
-   (optionally) `pip install "htmldate[speed]"`

The last version to support Python 3.6 and 3.7 is `htmldate==1.8.1`; for
Python 3.8 and 3.9 use the `1.9.x` series.

## Documentation

For more details on installation, Python & CLI usage, **please refer to
the documentation**:
[htmldate.readthedocs.io](https://htmldate.readthedocs.io/)

## License

This package is distributed under the [Apache 2.0
license](https://www.apache.org/licenses/LICENSE-2.0.html).

Versions prior to v1.8.0 are under GPLv3+ license.

## Context and contributions

Initially launched to create text databases for research purposes
at the Berlin-Brandenburg Academy of Sciences (DWDS and ZDL units),
this project continues to be maintained but its future development
depends on community support.

**If you value this software or depend on it for your product, consider
sponsoring it and contributing to its codebase**. Your support
will help maintain and enhance this package.
Visit the [Contributing page](https://github.com/adbar/htmldate/blob/master/CONTRIBUTING.md)
for more information.

Reach out via the software repository or the [contact page](https://adrien.barbaresi.eu/)
for inquiries, collaborations, or feedback.

[![JOSS article reference DOI: 10.21105/joss.02439](https://img.shields.io/badge/JOSS-10.21105%2Fjoss.02439-brightgreen)](https://doi.org/10.21105/joss.02439)
[![Zenodo archive DOI: 10.5281/zenodo.3459599](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.3459599-blue)](https://doi.org/10.5281/zenodo.3459599)


``` shell
@article{barbaresi-2020-htmldate,
  title = {{htmldate: A Python package to extract publication dates from web pages}},
  author = "Barbaresi, Adrien",
  journal = "Journal of Open Source Software",
  volume = 5,
  number = 51,
  pages = 2439,
  url = {https://doi.org/10.21105/joss.02439},
  publisher = {The Open Journal},
  year = 2020,
}
```

-   Barbaresi, A. \"[htmldate: A Python package to extract publication
    dates from web pages](https://doi.org/10.21105/joss.02439)\",
    Journal of Open Source Software, 5(51), 2439, 2020. DOI:
    10.21105/joss.02439
-   Barbaresi, A. \"[Generic Web Content Extraction with Open-Source
    Software](https://hal.archives-ouvertes.fr/hal-02447264/document)\",
    Proceedings of KONVENS 2019, Kaleidoscope Abstracts, 2019.
-   Barbaresi, A. \"[Efficient construction of metadata-enhanced web
    corpora](https://hal.archives-ouvertes.fr/hal-01371704v2/document)\",
    Proceedings of the [10th Web as Corpus Workshop
    (WAC-X)](https://www.sigwac.org.uk/wiki/WAC-X), 2016.


## Acknowledgements

Kudos to the following software libraries:

-   [lxml](http://lxml.de/),
    [dateparser](https://github.com/scrapinghub/dateparser)
-   A few patterns are derived from the
    [python-goose](https://github.com/grangier/python-goose),
    [metascraper](https://github.com/ianstormtaylor/metascraper),
    [newspaper](https://github.com/codelucas/newspaper) and
    [articleDateExtractor](https://github.com/Webhose/article-date-extractor)
    libraries. This module extends their coverage and robustness
    significantly.
