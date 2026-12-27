#!/usr/bin/env python3
"""Run every SQL excerpt in postgres_compactly.html on a PostgreSQL 17 server.

Each <pre class="ex"> block is run with psql in a database of its own, one
statement at a time. Three things are checked:

1. Errors. A statement may fail only if a comment on it says ERROR, and a
   statement whose comment says ERROR must fail. When the comment quotes a
   message (``-- ERROR: integer out of range``), the text up to " (", "…" or
   "..." must be part of the message the server gave.

2. Results stated in comments: the first comment after a statement, when it
   (or its part before two spaces, " (" or " — ") reads as a value:

     SELECT 1/2;                 -- 0             a one-row, one-column result
     SELECT lower(r), upper(r)   -- 1, 5          one row, several columns
     SELECT * FROM div_mod(17,5) -- q=3, r=2      ... by column name
     SELECT unnest(ARRAY[1,2]);  -- 2 rows        the number of rows
     SHOW work_mem;              -- 4MB

   Quotes round a value are optional, true/false match t/f, and NULL matches
   an empty cell. Comments that are prose, or start with "e.g.", are not
   checked.

3. Output. The "Output" block under an excerpt is what psql printed; it must
   match a fresh run exactly. --update rewrites the blocks instead.

Attributes on the <pre> element, invisible to readers, adapt a block:

  data-check="skip"      Not runnable: a grammar template, a configuration
                         file, shell commands, two sessions side by side.
  data-output="varies"   The output differs from run to run (the time, a
                         random UUID, process ids). Errors and comments are
                         still checked, and the block's column headings,
                         command tags and messages must still match, but
                         not its values.

  data-setup="..."       SQL run first, without output, to create what the
                         excerpt takes as given.

A <details class="pg17-setup"> block before an excerpt is setup too, one the
reader can open; it runs before any data-setup.

The server must be PostgreSQL 17, started with
shared_preload_libraries = 'pg_stat_statements', and the user a superuser.
Use a server kept for this purpose: before each excerpt the checker DROPS
every database but postgres, every role but its own, and resets ALTER SYSTEM
settings. The quickest way to get one:

  docker run -d --name pgbook -e POSTGRES_PASSWORD=postgres postgres:17 \
      -c shared_preload_libraries=pg_stat_statements

psql is found one of two ways:

  --docker NAME   run psql inside the container NAME (an official postgres
                  image), so the client matches the server
  (default)       run the local psql, connecting as PGHOST, PGPORT, PGUSER
                  and PGPASSWORD say

Usage: check_postgres_excerpts.py [-v] [--update] [--docker NAME]
                                  [--only TEXT] [BOOK.html]
"""

import argparse
import html
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_BOOK = ROOT / "postgres_compactly.html"
TIMEOUT = 120
SERVER_MAJOR = 17
MARK = "--pgbook-mark-"

WRAP_BEGIN, WRAP_END = "<!-- pg17:wrap -->", "<!-- pg17:/wrap -->"
OUT_BEGIN, OUT_END = "<!-- pg17:begin -->", "<!-- pg17:end -->"

WRAP_RE = re.compile(re.escape(WRAP_BEGIN) + r".*?" + re.escape(WRAP_END), re.S)
PRE_RE = re.compile(
    r'<pre class="ex"(?P<attrs>[^>]*)><code class="(?P<cls>[^"]*)">'
    r"(?P<code>.*?)</code></pre>", re.S)
SETUP_RE = re.compile(
    r'<details class="pg17-setup"><summary>Setup</summary>\s*'
    r'<pre class="ex"><code class="language-sql">(?P<code>.*?)</code></pre>\s*'
    r"</details>", re.S)
OUTPUT_RE = re.compile(
    re.escape(OUT_BEGIN) + r'\s*<details class="pg17"><summary>Output</summary>\s*'
    r'<pre class="pg17-log">(?P<log>.*?)</pre>\s*</details>\s*' + re.escape(OUT_END),
    re.S)
HEADING_RE = re.compile(r"<h[23][^>]*>(.*?)</h[23]>", re.S)


def untag(s):
    return html.unescape(re.sub(r"<[^>]+>", "", s))


class Excerpt:
    def __init__(self, text, start, end, pre, setup, output):
        self.start, self.end = start, end          # span of the whole unit
        self.pre_html = pre.group(0)
        self.attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', pre.group("attrs")))
        self.code = untag(pre.group("code"))
        self.setup_html = setup.group(0) if setup else ""
        self.setup = html.unescape(setup.group("code")) if setup else ""
        if "data-setup" in self.attrs:
            self.setup += "\n" + html.unescape(self.attrs["data-setup"])
        self.output = html.unescape(output.group("log")) if output else None
        self.line = text.count("\n", 0, start + (0 if not setup and not output
                                                 else text[start:end].find(self.pre_html))) + 1
        heads = [m for m in HEADING_RE.finditer(text, 0, start)]
        self.heading = untag(heads[-1].group(1)) if heads else ""
        self.skip = self.attrs.get("data-check") == "skip"
        self.varies = self.attrs.get("data-output") == "varies"

    def label(self):
        return f"line {self.line} ({self.heading})"

    def render(self, log):
        """The unit's HTML with the given output (None: no Output block)."""
        if log is None and not self.setup_html:
            return self.pre_html
        parts = [WRAP_BEGIN, '<div class="pg17-host">']
        if self.setup_html:
            parts.append(self.setup_html)
        parts.append(self.pre_html)
        if log is not None:
            parts += [OUT_BEGIN, '<details class="pg17"><summary>Output</summary>',
                      f'<pre class="pg17-log">{html.escape(log)}</pre>', "</details>",
                      OUT_END]
        parts += ["</div>", WRAP_END]
        return "\n".join(parts)


def find_excerpts(text):
    out, pos = [], 0
    wraps = [(m.start(), m.end()) for m in WRAP_RE.finditer(text)]
    for ws, we in wraps:
        for m in PRE_RE.finditer(text, pos, ws):
            out.append(Excerpt(text, m.start(), m.end(), m, None, None))
        chunk = text[ws:we]
        setup = SETUP_RE.search(chunk)
        body = chunk[setup.end():] if setup else chunk
        pre = PRE_RE.search(body)
        if pre and PRE_RE.search(body, pre.end()):
            raise SystemExit(f"two excerpts inside one wrapper at line {text.count(chr(10), 0, ws) + 1}")
        if not pre:
            raise SystemExit(f"no excerpt inside the wrapper at line {text.count(chr(10), 0, ws) + 1}")
        out.append(Excerpt(text, ws, we, pre, setup, OUTPUT_RE.search(body)))
        pos = we
    for m in PRE_RE.finditer(text, pos):
        out.append(Excerpt(text, m.start(), m.end(), m, None, None))
    return out


# --------------------------------------------------------------------------
# Splitting an excerpt into statements, the way psql does.

class Item:
    def __init__(self, kind, text, line):
        self.kind = kind            # "sql", "meta" or "comment"
        self.text = text            # sql/meta: what is sent, without trailing comments
        self.line = line            # 1-based line in the excerpt
        self.comments = []          # comment texts that speak about this item
        self.inner = 0              # how many of them sit inside the statement
        self.out = ""


IDENT = re.compile(r"[A-Za-z_\u0080-\uffff][A-Za-z0-9_$\u0080-\uffff]*")
DOLLAR = re.compile(r"\$([A-Za-z_\u0080-\uffff][A-Za-z0-9_\u0080-\uffff]*)?\$")
BODY_START = re.compile(r"\s*CREATE\s+(OR\s+REPLACE\s+)?(FUNCTION|PROCEDURE)\b", re.I)


def split(code):
    """Yield Items in source order. Comments inside a statement stay in its
    text and are also listed in .comments; a comment after the semicolon on
    the same line, and comment-only lines directly below, are attached to
    the statement they follow."""
    items, i, n = [], 0, len(code)
    buf_start = None            # index where the current statement began
    inner = []                  # comments seen inside the current statement
    paren = begin = 0
    last = None                 # the last sql/meta item, while comments may still attach
    line_of = lambda k: code.count("\n", 0, k) + 1

    def close(end):
        nonlocal buf_start, inner, paren, begin, last
        it = Item("sql", code[buf_start:end], line_of(buf_start))
        it.comments = inner
        it.inner = len(inner)
        items.append(it)
        buf_start, inner, paren, begin, last = None, [], 0, 0, it

    while i < n:
        c = code[i]
        if c == "\n":
            # a blank line ends the run of comments attached to a statement
            if buf_start is None and code[i + 1:i + 2] in ("\n", ""):
                last = None
            i += 1
        elif c in " \t\r":
            i += 1
        elif code.startswith("--", i):
            j = code.find("\n", i)
            j = n if j < 0 else j
            text = code[i + 2:j].strip()
            if buf_start is not None:
                inner.append(text)
            elif last is not None:
                last.comments.append(text)
            else:
                items.append(Item("comment", text, line_of(i)))
            i = j
        elif code.startswith("/*", i):
            depth, j = 1, i + 2
            while j < n and depth:
                if code.startswith("/*", j):
                    depth, j = depth + 1, j + 2
                elif code.startswith("*/", j):
                    depth, j = depth - 1, j + 2
                else:
                    j += 1
            if buf_start is None:
                buf_start = i
            i = j
        elif c == "\\":
            j = code.find("\n", i)
            j = n if j < 0 else j
            line = code[i:j]
            if buf_start is not None:      # \gset, \gexec, \g ...: sends the statement
                close(j)
                last.text = last.text.rstrip()
            else:
                # a "-- comment" after a meta-command is an argument to psql,
                # except for the commands that ignore it; keep the line whole
                it = Item("meta", line.rstrip(), line_of(i))
                m = re.search(r"\s--\s(.*)$", line)
                if m:
                    it.comments.append(m.group(1).strip())
                    it.text = line[:m.start()].rstrip()
                items.append(it)
                last = it
            i = j
        else:
            if buf_start is None:
                buf_start, last = i, None
            if c == "'":
                esc = i > 0 and code[i - 1] in "eE" and not (i > 1 and (code[i - 2].isalnum() or code[i - 2] == "_"))
                j = i + 1
                while j < n:
                    if esc and code[j] == "\\":
                        j += 2
                    elif code[j] == "'":
                        if code[j + 1:j + 2] == "'":
                            j += 2
                        else:
                            break
                    else:
                        j += 1
                i = j + 1
            elif c == '"':
                j = i + 1
                while j < n:
                    if code[j] == '"':
                        if code[j + 1:j + 2] == '"':
                            j += 2
                        else:
                            break
                    else:
                        j += 1
                i = j + 1
            elif c == "$" and (m := DOLLAR.match(code, i)) and not (i > 0 and (code[i - 1].isalnum() or code[i - 1] == "_")):
                j = code.find(m.group(0), m.end())
                i = n if j < 0 else j + len(m.group(0))
            elif c == "(":
                paren += 1
                i += 1
            elif c == ")":
                paren = max(0, paren - 1)
                i += 1
            elif c == ";":
                if paren == 0 and begin == 0:
                    close(i + 1)
                    # COPY ... FROM STDIN: the data lines up to \. belong to it
                    if re.match(r"\s*COPY\b.*\bFROM\s+STDIN\b", last.text, re.I | re.S):
                        j = code.find("\n\\.", i)
                        j = n if j < 0 else j + 3
                        last.text += code[i + 1:j]
                        i = j
                        continue
                i += 1
            elif (m := IDENT.match(code, i)):
                word = m.group(0).upper()
                if BODY_START.match(code, buf_start):
                    if word in ("BEGIN", "CASE"):
                        begin += 1
                    elif word == "END" and begin:
                        begin -= 1
                i = m.end()
            else:
                i += 1
    if buf_start is not None and code[buf_start:].strip():
        close(n)
        last.text = last.text.rstrip()
    return items


# --------------------------------------------------------------------------
# Talking to the server.

class Server:
    def __init__(self, docker):
        self.docker = docker

    def psql(self, script, db="postgres", timeout=TIMEOUT):
        args = "psql -X -v VERBOSITY=default -P pager=off -d " + db
        if self.docker:
            cmd = ["docker", "exec", "-i", "-e", "PGOPTIONS", self.docker, "sh", "-c",
                   f"exec {args} -U postgres 2>&1"]
        else:
            cmd = ["sh", "-c", f"exec {args} 2>&1"]
        env = dict(os.environ, PGOPTIONS="-c client_min_messages=notice", PGCLIENTENCODING="UTF8")
        try:
            p = subprocess.run(cmd, input=script, capture_output=True, text=True,
                               timeout=timeout, env=env)
        except subprocess.TimeoutExpired as e:
            out = e.stdout or ""
            if isinstance(out, bytes):
                out = out.decode("utf-8", "replace")
            return out + f"\n(timed out after {timeout} s)\n"
        return p.stdout

    def value(self, sql, db="postgres"):
        return self.psql(f"\\set QUIET on\n\\pset tuples_only on\n\\pset format unaligned\n{sql}\n", db).strip()

    def reset(self, create=None):
        """Drop everything an excerpt may have left behind in the cluster,
        then create the database named, if any."""
        script = r"""\set QUIET on
\o /dev/null
SET client_min_messages = error;
SELECT pg_terminate_backend(pid) FROM pg_stat_activity
 WHERE pid <> pg_backend_pid() AND backend_type = 'client backend';
SELECT format('DROP DATABASE IF EXISTS %I WITH (FORCE)', datname) FROM pg_database
 WHERE datname NOT IN ('postgres', 'template0', 'template1') \gexec
SELECT pg_drop_replication_slot(slot_name) FROM pg_replication_slots;
ALTER SYSTEM RESET ALL;
SELECT pg_reload_conf();
SELECT format('DROP OWNED BY %I CASCADE', rolname) FROM pg_roles
 WHERE oid >= 16384 AND rolname <> current_user \gexec
SELECT format('DROP ROLE %I', rolname) FROM pg_roles
 WHERE oid >= 16384 AND rolname <> current_user \gexec
SELECT format('DROP TABLESPACE %I', spcname) FROM pg_tablespace
 WHERE oid >= 16384 \gexec
"""
        if create:
            script += f"CREATE DATABASE {create};\n"
        return self.psql(script)


def run(server, ex, items):
    """Run the excerpt in a new database; fill in each item's .out.
    Returns an error string if the run itself went wrong, else None."""
    out = server.reset(create="book")
    if out.strip():
        return "could not reset the cluster:\n" + out.strip()
    script = []
    if ex.setup.strip():
        script += ["\\set QUIET on", "\\set ON_ERROR_STOP on",
                   "SET client_min_messages = warning;", ex.setup.rstrip(),
                   "RESET client_min_messages;", "\\set ON_ERROR_STOP off", "\\set QUIET off"]
    script.append(f"\\echo {MARK}start")
    runnable = [it for it in items if it.kind != "comment"]
    for k, it in enumerate(runnable):
        script.append(it.text)
        if k < len(runnable) - 1:        # the last one ends with the input
            script.append(f"\\echo {MARK}{k}")
    out = server.psql("\n".join(script) + "\n", db="book")
    head, sep, rest = out.partition(f"{MARK}start\n")
    if not sep:
        return "setup failed:\n" + out.strip()
    for k, it in enumerate(runnable):
        if k == len(runnable) - 1:
            it.out = rest.rstrip("\n")
            break
        chunk, sep, rest = rest.partition(f"{MARK}{k}\n")
        if not sep:
            it.out = chunk.rstrip("\n")
            return (f"statement at excerpt line {it.line} swallowed what follows it "
                    f"(unterminated quote, or psql stopped):\n{chunk.strip()[-600:]}")
        it.out = chunk.rstrip("\n")
    return None


def render_log(items):
    blocks = []
    for it in items:
        if it.kind == "comment":
            continue
        blocks.append(it.text.strip("\n") + ("\n" + it.out if it.out else ""))
    return "\n\n".join(blocks)


# --------------------------------------------------------------------------
# Checking comments against what happened.

def parse_result(out):
    """(columns, rows) of the first aligned result table in out, or None.
    Cells that span lines make the table unreadable here: None."""
    lines = out.split("\n")
    for k in range(1, len(lines)):
        if re.fullmatch(r"-+(\+-+)*", lines[k]) and lines[k]:
            cols = [c.strip() for c in lines[k - 1].split("|")]
            cuts = [m.start() for m in re.finditer(r"\+", lines[k])]
            rows = []
            for ln in lines[k + 1:]:
                if re.fullmatch(r"\(\d+ rows?\)", ln):
                    return cols, rows
                cells = ln.split("|")
                if len(cells) != len(cols) and ln.isascii():
                    # a value contains "|": cut at the column positions
                    cells = [ln[a:b] for a, b in zip([0] + [c + 1 for c in cuts], cuts + [len(ln)])]
                if ln.endswith("+") or len(cells) != len(cols):
                    return None
                rows.append([c.strip() for c in cells])
            return None
    return None


def error_of(out):
    m = re.search(r"^(?:psql:[^\n]*?)?ERROR:  (.*)$", out, re.M)
    return m.group(1) if m else None


def norm(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] == "'":
        v = v[1:-1].replace("''", "'")
    low = v.lower()
    if low in ("true", "t"):
        return "t"
    if low in ("false", "f"):
        return "f"
    if low == "null":
        return ""
    return v


def loose(v):
    """Ignore spacing differences inside values: {"a":1} vs {"a": 1}."""
    return re.sub(r"\s+", "", norm(v))


def same(said, got):
    """Does the comment's value match the cell? "5 bytes" matches 5."""
    if loose(said) == loose(got):
        return True
    m = re.fullmatch(r"(\S+) [a-z][a-z ]*", said.strip())
    return bool(m) and loose(m.group(1)) == loose(got)


VALUE_LIKE = re.compile(
    r"""^( -?\d[\d_.,eE+:\- ]*\S*      # a number, date or time
        | '.*'                          # a quoted string
        | [{\[(<"].*                    # json, array, row, range
        | (true|false|t|f|null|nan|-?infinity)
        )$""", re.I | re.X)


def readings(text):
    cuts = [m.start() for m in re.finditer(r"\s{2,}| \(| — | - | ←| →", text)]
    return [text] + [text[:i].strip() for i in sorted(cuts, reverse=True)]


def check_comment(text, out):
    """None if the comment makes no checkable claim, True/False otherwise;
    with the reason when False."""
    t = text.strip()
    if not t or t.lower().startswith(("e.g.", "eg ", "→ e.g.")):
        return None, ""
    t = re.sub(r"^[→=]\s*", "", t)
    res = parse_result(out)
    m = re.match(r"^(\d+|no|zero) rows?\b", t, re.I)
    if m and res:
        want = 0 if m.group(1).lower() in ("no", "zero") else int(m.group(1))
        return len(res[1]) == want, f"{len(res[1])} rows"
    if re.match(r"^(empty\b|\(0 rows\))", t, re.I) and res:
        return len(res[1]) == 0, f"{len(res[1])} rows"
    if res is None:
        # a command tag, e.g. INSERT 0 1, or the value SHOW printed
        for r in readings(t):
            if re.fullmatch(r"[A-Z]+( [A-Z]+)*( \d+)+", r):
                return r in out.split("\n"), out.strip()
        return None, ""
    cols, rows = res
    if len(rows) > 1 and len(cols) == 1:
        # one column, several rows: "a, b, c" lists them in order
        got = ", ".join(r[0] for r in rows)
        for r in readings(t):
            parts = re.split(r",\s+", r)
            if len(parts) == len(rows):
                if all(same(a, b[0]) for a, b in zip(parts, rows)):
                    return True, got
                if set(map(loose, parts)) == {loose(b[0]) for b in rows}:
                    return False, got
        return None, ""
    if len(rows) != 1:
        return None, ""
    row = rows[0]
    got = ", ".join(row)
    for r in readings(t):
        # name=value, name=value
        pairs = re.findall(r"([\w()*]+)\s*=\s*([^,]+)", r)
        if pairs and len(pairs) == len(row) and all(p[0] in cols for p in pairs):
            ok = all(same(v, row[cols.index(k)]) for k, v in pairs)
            return ok, got
        if len(row) == 1:
            if same(r, row[0]):
                return True, got
        else:
            parts = [p for p in re.split(r",\s+|\s+\|\s+", r)]
            if len(parts) == len(row) and all(same(a, b) for a, b in zip(parts, row)):
                return True, got
    for r in readings(t):
        if len(row) == 1 and VALUE_LIKE.match(r):
            return False, got
    if len(row) > 1:
        r = readings(t)[-1]
        parts = re.split(r",\s+|\s+\|\s+", r)
        if len(parts) == len(row) and all(VALUE_LIKE.match(p.strip()) for p in parts):
            return False, got
    return None, ""


def check_items(items, verbose_notes):
    problems = []
    for it in items:
        if it.kind == "comment":
            continue
        err = error_of(it.out)
        said = [c for c in it.comments if re.search(r"\bERROR\b", c)]
        if not said:
            # a comment the statement swallowed, as an unterminated /* does
            said = re.findall(r"--\s*(.*\bERROR\b.*)", it.text)
        where = f"excerpt line {it.line}: {it.text.strip().splitlines()[0][:70]}"
        if err and not said:
            problems.append(f"{where}\n      failed, and no comment says ERROR: {err}")
            continue
        if said and not err:
            problems.append(f"{where}\n      comment says ERROR but the statement succeeded")
            continue
        if said:
            # the message may run on over the comment lines that follow
            k = it.comments.index(said[0]) if said[0] in it.comments else len(it.comments)
            full = " ".join([said[0]] + it.comments[k + 1:])
            m = re.search(r"\bERROR:\s*(.*)", full)
            if m:
                quoted = re.split(r" \(|…|\.\.\.|  ", m.group(1))[0].strip()
                flat = lambda s: re.sub(r"\s+", " ", s)
                first = re.split(r" \(|…|\.\.\.|  ", re.search(r"\bERROR:\s*(.*)", said[0]).group(1))[0].strip()
                if first and flat(first) not in flat(err) and flat(quoted) not in flat(err):
                    problems.append(f"{where}\n      comment quotes: {first}\n      server said:    {err}")
            continue
        # the result is stated by the first comment after the statement
        for c in it.comments[it.inner:it.inner + 1]:
            ok, got = check_comment(c, it.out)
            if ok is False:
                problems.append(f"{where}\n      comment says: {c}\n      result is:    {got}")
            elif ok is None and verbose_notes is not None and c:
                verbose_notes.append(f"{where}  -- {c}")
    return problems


def skeleton(log):
    """What must stay the same in an output that varies from run to run."""
    keep, lines = [], log.split("\n")
    for k, ln in enumerate(lines):
        if re.match(r"(psql:.*)?(ERROR|NOTICE|WARNING|DETAIL|HINT):", ln):
            keep.append(re.sub(r"\d+", "N", ln))
        elif k + 1 < len(lines) and re.fullmatch(r"-+(\+-+)*", lines[k + 1]) and lines[k + 1]:
            keep.append(" | ".join(c.strip() for c in ln.split("|")))
        elif re.fullmatch(r"[A-Z]+( [A-Z]+)*( \d+)*", ln):
            keep.append(re.sub(r"\d+", "N", ln))
    return keep


def diff(a, b):
    import difflib
    return "\n".join("      " + ln for ln in difflib.unified_diff(
        a.split("\n"), b.split("\n"), "in the book", "from the server", lineterm="", n=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("book", nargs="?", default=DEFAULT_BOOK, type=pathlib.Path)
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--update", action="store_true", help="rewrite the Output blocks")
    ap.add_argument("--docker", metavar="NAME", default=os.environ.get("PGBOOK_DOCKER"))
    ap.add_argument("--only", metavar="TEXT", help="only excerpts whose heading contains TEXT")
    ap.add_argument("--notes", action="store_true", help="list comments that were not checked")
    args = ap.parse_args()

    server = Server(args.docker)
    ver = server.value("SHOW server_version_num;")
    if not ver.isdigit():
        raise SystemExit(f"cannot reach the server:\n{ver}")
    if int(ver) // 10000 != SERVER_MAJOR:
        raise SystemExit(f"the book targets PostgreSQL {SERVER_MAJOR}; this server is {ver}")
    if server.value("SELECT rolsuper FROM pg_roles WHERE rolname = current_user;") != "t":
        raise SystemExit("the checker needs a superuser")

    text = args.book.read_text()
    excerpts = find_excerpts(text)
    failed = skipped = ran = 0
    new_units = {}
    notes = [] if args.notes else None
    for ex in excerpts:
        if args.only and args.only.lower() not in ex.heading.lower():
            continue
        if ex.skip:
            skipped += 1
            if args.verbose:
                print(f"skip  {ex.label()}")
            if ex.output is not None:
                failed += 1
                print(f"FAIL  {ex.label()}\n      a skipped excerpt has an Output block")
            continue
        ran += 1
        items = split(ex.code)
        problem = run(server, ex, items)
        problems = [problem] if problem else check_items(items, notes)
        log = render_log(items)
        if not problem:
            if args.update:
                if ex.output is None or not ex.varies or skeleton(ex.output) != skeleton(log):
                    new_units[ex] = log
            elif ex.output is None:
                problems.append("no Output block; run with --update")
            elif ex.varies:
                if skeleton(ex.output) != skeleton(log):
                    problems.append("the shape of the output changed:\n" + diff(
                        "\n".join(skeleton(ex.output)), "\n".join(skeleton(log))))
            elif ex.output != log:
                problems.append("output differs:\n" + diff(ex.output, log))
        if problems:
            failed += 1
            print(f"FAIL  {ex.label()}")
            for p in problems:
                print("    " + p)
        elif args.verbose:
            print(f"ok    {ex.label()}")
    server.reset()

    if args.update and new_units:
        out, pos = [], 0
        for ex in excerpts:
            out.append(text[pos:ex.start])
            out.append(ex.render(new_units[ex]) if ex in new_units else text[ex.start:ex.end])
            pos = ex.end
        out.append(text[pos:])
        args.book.write_text("".join(out))
        print(f"rewrote {len(new_units)} Output blocks")
    if notes:
        print("\nComments not checked:")
        for n in notes:
            print("  " + n)
    print(f"{ran} excerpts run, {skipped} skipped, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
