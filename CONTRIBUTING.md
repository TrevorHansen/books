# Contributing

Fixes are welcome. If you find a mistake in *Python Compactly* (wrong
output in a comment, an example that does not run, unclear wording), open a
pull request, or an issue if you would rather just report it.

## Making a change

The whole book is one file, `python_compactly.html`. Edit it directly and
open a pull request.

Every Python excerpt is run by CI on each pull request. To run the same check
locally (Python 3.12 or later):

```sh
uv run --with pytest --with numpy --with requests --with mypy --with tzdata \
    python tests/check_python_excerpts.py -v
```

An excerpt passes if it runs without an exception that its comment does not
announce (`d["c"]   # KeyError` may raise `KeyError`), and every result its
comments state is right: `s[0]  # "h"` checks the value, `print(p)  # (3, 4)`
checks the output, and `lst.pop()  # 6; lst = [1, 2]` also checks `lst`
afterwards. Prose comments and ones starting `e.g.` are not checked. If a new
excerpt relies on names defined elsewhere in the book, give its `<pre>` a
`data-setup="..."` attribute with the code that defines them. If it is not
runnable code (a grammar template, a list of method signatures), give it
`data-check="skip"`.

Use British spelling in prose and comments (but keep Python's own names, such as `normalize`, as they are). Keep examples short and in the book's existing style: code on the left of the
comment, the result or explanation in the comment.
