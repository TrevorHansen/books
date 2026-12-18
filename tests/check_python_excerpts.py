#!/usr/bin/env python3
"""Run every Python excerpt in python_compactly.html.

Each <pre class="ex"><code class="language-python"> block is run on its own,
in a fresh interpreter and an empty temporary directory, one top-level
statement at a time. A statement may raise only if its comment names the
exception (e.g. ``d["c"]   # KeyError``) or says it is an error; any other
exception fails the check. A clean ``sys.exit(0)`` is allowed and the
excerpt carries on.

Comments that state a result are checked too, when the statement is on one
line and the comment (or its part before " (", " — ", " - " or ", word")
is a Python literal:

  s[0]           # "h"                  the value of the expression
  x = 2 ** 10    # 1024                 the value assigned to x
  print(p)       # (3, 4)               what print() wrote
  lst.pop()      # 6; lst = [1, 2]      and a variable's value afterwards
  range(3)       # 0, 1, 2              an iterable, compared as a tuple
  type(42)       # <class 'int'>        compared with repr()

Comments that are prose ("# True/False", "# in-place sort") or start with
"e.g." or contain "..." are not checked.

Two optional attributes on the <pre> element, invisible to readers, adapt an
excerpt to running:

  data-setup="..."   Python run first, to supply names that the excerpt takes
                     as given (``lst``, ``f``, an import shown elsewhere).
  data-check="skip"  The block is not runnable code: a grammar template, a
                     list of method signatures, ``case`` clauses on their own.
                     Skipped blocks are counted and listed with -v.
  data-typecheck     Also run mypy on the block. The lines mypy reports must
                     be exactly the lines whose comment says "type error".
                     Needs mypy installed; without it these checks are
                     reported as not run.
  data-min-python="3.14"
                     The block uses syntax or library features from that
                     version on; it is skipped (and counted) on older ones.

Top-level ``await``/``async for``/``async with`` are allowed, as in the
asyncio REPL. The statements under ``if __name__ == "__main__":`` are run and
checked one at a time, like top-level ones. ``__file__`` is the excerpt's file,
so processes started with spawn or forkserver (the Linux default from 3.14)
re-import the excerpt as they would a script: one that starts processes
without the ``__main__`` guard fails here as it does for a reader.

Usage: check_python_excerpts.py [-v] [BOOK.html]
"""

import html.parser
import importlib.util
import io
import re
import tokenize
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_BOOK = ROOT / "python_compactly.html"
TIMEOUT = 30

# Runs inside the child interpreter. It executes the excerpt in the globals of
# __main__, so functions it defines pickle normally (multiprocessing).
CHILD = r'''
def _main():
    import ast, asyncio, inspect, io, itertools, re, sys, tokenize

    def readings(text):
        # Readings of one claim, longest first: "True (checks keys)" gives
        # "True (checks keys)" and then "True".
        cuts = [m.start() for m in re.finditer(r" \(| — | - |, (?=[a-z])", text)]
        return [text] + [text[:i].strip() for i in reversed(cuts)]

    def literal(text):
        # The first reading that is a Python literal, else None.
        for r in readings(text):
            if not r or r.startswith("e.g") or "..." in r or "…" in r:
                return None
            try:
                return (ast.literal_eval(r), r)
            except Exception:
                continue
        return None

    def same(lit, value):
        if type(lit) is tuple and not isinstance(value, (str, bytes, tuple)):
            try:
                it = iter(value)
            except TypeError:
                return lit == value
            return tuple(itertools.islice(it, len(lit) + 1)) == lit
        return lit == value

    NOTHING = object()

    def check(value, printed, comment, g):
        # Yield (ok, claim, actual) for each checkable claim in a comment.
        #   expr          # 42              the value of expr
        #   x = expr      # 42              the value assigned to x
        #   print(x)      # (3, 4)          what print wrote
        #   lst.pop()     # 6; lst = [1]    a variable's value afterwards
        parts = comment.lstrip("#").strip().split("; ")
        for k, part in enumerate(parts):
            m = re.fullmatch(r"([A-Za-z_]\w*) = (.+)", part)
            if m and m.group(1) in g:
                got = literal(m.group(2))
                if got:
                    v = g[m.group(1)]
                    yield same(got[0], v), part, f"{m.group(1)} = {v!r}"
                continue
            if k:
                continue
            if printed is not None:
                text = printed.rstrip("\n")
                if any(r == text for r in readings(part)):
                    continue
                got = literal(part)
                if got:
                    try:
                        ok = ast.literal_eval(text) == got[0]
                    except Exception:
                        ok = False
                    yield ok, part, f"printed {text!r}"
                continue
            if value is NOTHING:
                continue
            got = literal(part)
            if got:
                yield same(got[0], value), got[1], f"value is {value!r}"
            elif any(r in (repr(value), str(value)) for r in readings(part)):
                yield True, part, ""   # e.g. "<class 'int'>": matches its repr
            elif part.startswith("<class "):
                yield False, part.split(">")[0] + ">", f"value is {value!r}"

    path, setup = sys.argv[1], sys.argv[2]
    src = open(path, encoding="utf-8").read()
    g = globals()
    g["__file__"] = path       # so spawn/forkserver children can re-import it
    exec(compile(setup, "<setup>", "exec"), g)
    tree = ast.parse(src)
    comments = {}
    for tok in tokenize.generate_tokens(io.StringIO(src).readline):
        if tok.type == tokenize.COMMENT:
            comments[tok.start[0]] = tok.string
    nlines = src.count("\n") + 1
    def main_guard(node):
        return (isinstance(node, ast.If) and not node.orelse
                and ast.unparse(node.test) == "__name__ == '__main__'")

    # __name__ is "__main__" here, so running the guarded statements as
    # top-level ones changes nothing, and lets their comments be checked.
    body = [n for node in tree.body
            for n in (node.body if main_guard(node) else [node])]
    wrong = []
    checked = 0
    for i, node in enumerate(body):
        # A statement's comments run to the line before the next statement,
        # so a trailing comment-only line still belongs to it.
        last = body[i + 1].lineno - 1 if i + 1 < len(body) else nlines
        text = " ".join(c for n, c in comments.items() if node.lineno <= n <= last)
        own = " ".join(c for n, c in comments.items()
                       if node.lineno <= n <= node.end_lineno)
        is_expr = isinstance(node, ast.Expr)
        tree1 = ast.Expression(node.value) if is_expr else ast.Module([node], [])
        code = compile(tree1, path, "eval" if is_expr else "exec",
                       flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
        try:
            is_print = (is_expr and isinstance(node.value, ast.Call)
                        and isinstance(node.value.func, ast.Name)
                        and node.value.func.id == "print"
                        and not node.value.keywords)
            if is_print:
                buf, real = io.StringIO(), sys.stdout
                sys.stdout = buf
            try:
                if code.co_flags & inspect.CO_COROUTINE:
                    value = asyncio.run(eval(code, g))
                else:
                    value = eval(code, g)
            finally:
                if is_print:
                    sys.stdout = real
            printed = buf.getvalue() if is_print else None
            if is_print:
                subject = NOTHING
            elif is_expr:
                subject = value
            elif (isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign))
                  and isinstance(getattr(node, "target", None) or node.targets[0], ast.Name)
                  and len(getattr(node, "targets", [None])) == 1):
                subject = g.get((getattr(node, "target", None) or node.targets[0]).id,
                                NOTHING)
            else:
                subject = NOTHING
            if node.lineno == node.end_lineno and node.lineno in comments:
                for ok, claim, actual in check(subject, printed,
                                               comments[node.lineno], g):
                    checked += 1
                    if not ok:
                        print(f"line {node.lineno}: {actual}, comment says {claim}",
                              file=sys.stderr)
                        wrong.append(node.lineno)
            # Drop our references so that sys.getrefcount() in the excerpts
            # sees only the excerpt's own.
            value = subject = None
        except SystemExit as e:
            if e.code not in (None, 0):
                raise
        except BaseException as e:
            names = set()
            pending = [e]
            while pending:
                x = pending.pop()
                names.update(c.__name__ for c in type(x).__mro__)
                pending.extend(getattr(x, "exceptions", ()))
            if any(n in text for n in names) or "error" in own.lower():
                continue
            print(f"line {node.lineno}: unexpected {type(e).__name__}: {e}",
                  file=sys.stderr)
            sys.exit(1)
    sys.__stderr__.write(f"@@checked {checked}\n")
    if wrong:
        sys.exit(1)

_m = _main
del _main
_m()
'''


class Excerpts(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks = []
        self._pre = None
        self._buf = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "pre" and "ex" in (a.get("class") or "").split():
            self._pre = (a, self.getpos()[0])
        elif tag == "code" and self._pre and self._buf is None:
            if "language-python" in (a.get("class") or "").split():
                self._buf = []

    def handle_endtag(self, tag):
        if tag == "pre" and self._pre:
            if self._buf is not None:
                attrs, line = self._pre
                self.blocks.append((line, attrs, "".join(self._buf)))
            self._pre = self._buf = None

    def handle_data(self, data):
        if self._buf is not None:
            self._buf.append(data)


def typecheck(path, code):
    """Return None if mypy's errors are exactly the "type error" lines."""
    expected = set()
    for tok in tokenize.generate_tokens(io.StringIO(code).readline):
        if tok.type == tokenize.COMMENT and "type error" in tok.string.lower():
            expected.add(tok.start[0])
    r = subprocess.run(
        [sys.executable, "-m", "mypy", "--no-error-summary", "--hide-error-context",
         "--no-color-output", "--no-incremental", path],
        capture_output=True, text=True, timeout=TIMEOUT)
    found = {int(m.group(1)) for m in re.finditer(r":(\d+): error:", r.stdout)}
    if found == expected:
        return None
    return (f"mypy reported errors on lines {sorted(found)}, comments say "
            f"{sorted(expected)}\n{r.stdout.strip()}")


def main(argv):
    verbose = "-v" in argv
    args = [a for a in argv if a != "-v"]
    book = pathlib.Path(args[0]) if args else DEFAULT_BOOK
    text = book.read_text(encoding="utf-8")
    if "<pre class=&quot;" in text or "<code class=&quot;" in text:
        print(f"FAIL {book.name}: a <pre> or <code> tag has escaped quotes, "
              "so its excerpt would be skipped")
        return 1
    parser = Excerpts()
    parser.feed(text)
    passed, skipped, failed, claims = 0, [], [], 0
    have_mypy = importlib.util.find_spec("mypy") is not None
    typed, untyped = 0, 0
    for line, attrs, code in parser.blocks:
        if attrs.get("data-check") == "skip":
            skipped.append(line)
            continue
        need = attrs.get("data-min-python")
        if need and sys.version_info < tuple(int(p) for p in need.split(".")):
            skipped.append(line)
            continue
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, f"excerpt_L{line}.py")
            with open(path, "w", encoding="utf-8") as f:
                f.write(code + "\n")
            work = os.path.join(tmp, "cwd")
            os.mkdir(work)
            try:
                r = subprocess.run(
                    [sys.executable, "-c", CHILD, path, attrs.get("data-setup") or ""],
                    cwd=work, stdin=subprocess.DEVNULL, capture_output=True,
                    text=True, timeout=TIMEOUT)
                ok = r.returncode == 0
                err_lines = r.stderr.splitlines()
                claims += sum(int(l.split()[1]) for l in err_lines
                              if l.startswith("@@checked "))
                err = "\n".join(l for l in err_lines
                                if not l.startswith("@@checked "))
            except subprocess.TimeoutExpired:
                ok, err = False, f"timed out after {TIMEOUT}s"
            if ok and "data-typecheck" in attrs:
                if have_mypy:
                    typed += 1
                    problem = typecheck(path, code + "\n")
                    if problem:
                        ok, err = False, problem
                else:
                    untyped += 1
        if ok:
            passed += 1
        else:
            failed.append(line)
            print(f"FAIL {book.name}:{line}")
            print("    " + err.strip().replace("\n", "\n    "))
    print(f"{passed} passed, {len(failed)} failed, {len(skipped)} skipped "
          f"({len(parser.blocks)} Python excerpts; {claims} value comments checked)")
    if typed or untyped:
        print(f"{typed} excerpts type-checked with mypy"
              + (f"; {untyped} not, because mypy is not installed" if untyped else ""))
    if verbose and skipped:
        print("skipped lines: " + ", ".join(map(str, skipped)))
    return 1 if failed or not parser.blocks else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
