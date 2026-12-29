# Contributing

Fixes are welcome. If you find a mistake in *Python Compactly* or
*PostgreSQL Compactly* (wrong output in a comment, an example that does not
run, unclear wording), open a pull request, or an issue if you would rather
just report it.

## Making a change

Each book is one file, `python_compactly.html` or `postgres_compactly.html`.
Edit it directly and open a pull request.

### Python Compactly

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

### PostgreSQL Compactly

Every SQL excerpt is run by CI on a PostgreSQL 17 server. To run the same
check locally (Docker, and Python 3.9 or later):

```sh
docker run -d --name pgbook -e POSTGRES_PASSWORD=postgres postgres:17 \
    -c shared_preload_libraries=pg_stat_statements
python3 tests/check_postgres_excerpts.py --docker pgbook -v
```

Do not point it at a server you care about: it drops every other database
and role there. A statement may fail only if its comment says `ERROR`
(`SELECT 1/0;  -- ERROR: division by zero`), and a result stated in a comment
(`SELECT 1/2;  -- 0`) must be right. The **Output** block under each excerpt
is what psql printed and must match; after changing an excerpt, regenerate
it:

```sh
python3 tests/check_postgres_excerpts.py --docker pgbook --update
```

If a new excerpt needs tables that it does not create, give its `<pre>` a
`data-setup="..."` attribute with the SQL that creates them. If its output
differs from run to run, give it `data-output="varies"`; if it is not
runnable SQL, `data-check="skip"`. The book targets PostgreSQL 17 throughout,
so do not add notes such as "since version 15"; write "Postgres" in prose,
not "PG". State what a feature does and leave the choice to the reader: no
"prefer", "avoid", "always" or "never", and where a table or an example
already says something, do not repeat it in the prose.

Footnotes are numbered when the page loads, in the order their markers
appear, so the number typed in a new marker
(`<sup class="fnref"><a href="#fn-x">1</a></sup>`) and in its body
(`<p class="footnote" id="fn-x"><sup>1</sup>…`, in the Notes section at the
end) is only a placeholder.

### Both books

Use British spelling in prose and comments (but keep the language's own names, such as `normalize`, as they are). Keep examples short and in the book's existing style: code on the left of the
comment, the result or explanation in the comment.
