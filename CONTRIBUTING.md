## How to contribute


If you value this software or depend on it for your product,
consider sponsoring it and contributing to its codebase.
Your support will help ensure the sustainability and growth of the project.

There are many ways to contribute:

  * Sponsor the project: Show your appreciation [on GitHub](https://github.com/sponsors/adbar) or [ko-fi.com](https://ko-fi.com/adbarbaresi)
  * Find bugs and submit bug reports: Help make Htmldate an even more robust tool
  * Write code: Fix bugs or add new features by writing [pull requests](https://docs.github.com/en/pull-requests) with a list of what you have done

A special thanks to the [contributors](https://github.com/adbar/htmldate/graphs/contributors) who have played a part in Htmldate.


## Testing and evaluating the code


Here is how you can run the tests and code quality checks.
Pull requests will only be accepted if the changes are tested
and if there are no errors.

1. Install the necessary packages from a clone of the repository with `pip install -e ".[dev]"`
2. Run the tests and code quality tools:
   - Tests with `pytest`. Most tests run on saved pages, a few need a network connection
   - Type checking with `mypy` on the directory: `mypy htmldate/`
   - Linting with `ruff check .` and formatting with `ruff format htmldate tests`
   - Benchmark with `cd tests && TZ=Europe/Berlin python eval_gate.py`. The F1-scores must not drop below the floors set in the script


For further questions you can use [GitHub issues](https://github.com/adbar/htmldate/issues) or [E-Mail](https://adrien.barbaresi.eu/).

Thanks,

Adrien
