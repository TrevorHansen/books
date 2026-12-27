# Books

Concise references, each one self-contained HTML file whose examples are run
by CI.

| Book | File | Read it at |
| --- | --- | --- |
| Python Compactly | [python_compactly.html](python_compactly.html) | <https://minkeyrink.com/python_compactly.html> |
| PostgreSQL Compactly | [postgres_compactly.html](postgres_compactly.html) | <https://minkeyrink.com/postgres_compactly.html> |

## Contributing

Found a mistake? Pull requests with fixes are welcome; see
[CONTRIBUTING.md](CONTRIBUTING.md).

## Checking the Python excerpts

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

## Checking the PostgreSQL excerpts

Every SQL excerpt in *PostgreSQL Compactly* is run on a PostgreSQL 17 server
by [`tests/check_postgres_excerpts.py`](tests/check_postgres_excerpts.py), on
each push. To run it locally you need Docker and Python 3.9 or later:

```sh
docker run -d --name pgbook -e POSTGRES_PASSWORD=postgres postgres:17 \
    -c shared_preload_libraries=pg_stat_statements
python3 tests/check_postgres_excerpts.py --docker pgbook -v
```

Use a server kept for this: the checker drops every other database and role
on it before each excerpt. Each excerpt runs in a new database, one statement
at a time, and passes if:

- no statement fails unless its comment says `ERROR`, and one whose comment
  says `ERROR` does fail; a quoted message
  (`-- ERROR: integer out of range`) must be part of the server's message;
- the result stated in a comment is right: `SELECT 1/2;  -- 0` checks the
  value, `-- 1, 5` a row, `-- 2 rows` the row count. Prose comments and ones
  starting `e.g.` are not checked;
- the **Output** block under the excerpt is exactly what psql printed.

After changing an excerpt, regenerate its Output block with `--update`.
Excerpts whose output changes from run to run (the time, process ids) carry
`data-output="varies"`: only the shape of their output is compared. Ones that
are not runnable SQL (grammar templates, shell commands, configuration files,
two sessions side by side) carry `data-check="skip"`. An excerpt that takes
tables as given gets them from a visible **Setup** block or a hidden
`data-setup` attribute.

## Licence

MIT; see [LICENSE](LICENSE).
