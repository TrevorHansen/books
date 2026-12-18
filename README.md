# Python Compactly

A concise Python reference, as one self-contained HTML file: [python_compactly.html](python_compactly.html).
Read it at <https://minkeyrink.com/python_compactly.html>.

## Contributing

Found a mistake? Pull requests with fixes are welcome; see
[CONTRIBUTING.md](CONTRIBUTING.md).

## Checking the excerpts

Every Python excerpt in the book is run by
[`tests/check_python_excerpts.py`](tests/check_python_excerpts.py), on each
push, by the GitHub Actions workflow in `.github/workflows/`. To run it
locally (Python 3.12 or later):

```sh
uv run --with pytest --with numpy --with requests --with mypy --with tzdata \
    python tests/check_python_excerpts.py -v
```

An excerpt passes if it runs without an exception that its comment does not
announce, and every result its comments state is right: `s[0]  # "h"` checks
the value, `print(p)  # (3, 4)` checks the output, and
`lst.pop()  # 6; lst = [1, 2]` also checks `lst` afterwards. Prose comments
and ones starting `e.g.` are not checked. Excerpts that need names from their context get a hidden
`data-setup` attribute on their `<pre>`; ones that are not runnable code
(grammar templates, lists of method signatures) carry `data-check="skip"`.
Excerpts that need a newer Python than the one running (t-strings need 3.14)
carry `data-min-python="3.14"` and are skipped on older versions, so run the
check under the newest Python to cover every excerpt.

## Licence

MIT; see [LICENSE](LICENSE).
