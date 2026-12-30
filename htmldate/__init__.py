"""
Fast and robust publication dates from web pages,
with Python and on the command line.
"""

# meta
__title__ = "htmldate"
__author__ = "Adrien Barbaresi"
__license__ = "Apache-2.0"
__copyright__ = "Copyright 2017-present, Adrien Barbaresi"
__version__ = "1.11.0"


import logging

from .core import find_date

logging.getLogger(__name__).addHandler(logging.NullHandler())

__all__ = ["find_date"]
