#!/usr/bin/env python3

"""Inject iot2050-overview.css into Cockpit's system overview page."""

import os
import re
import tempfile


INDEX_HTML = "/usr/share/cockpit/systemd/index.html"
CSS_HREF = "iot2050-overview.css"
ANCHOR_RE = re.compile(
    r'^([ \t]*)<link\s+rel="stylesheet"\s+href="overview\.css"\s*/?>[ \t]*$',
    re.MULTILINE,
)


def main():
    try:
        with open(INDEX_HTML, encoding="utf-8") as stream:
            content = stream.read()
    except FileNotFoundError:
        raise SystemExit(f"Cockpit system overview page not found: {INDEX_HTML}")
    except OSError as error:
        raise SystemExit(f"Cannot read Cockpit system overview page: {error}")

    if f'href="{CSS_HREF}"' in content:
        return

    match = ANCHOR_RE.search(content)
    if match is None:
        raise SystemExit(
            f"Unexpected Cockpit system overview page structure: {INDEX_HTML}"
        )

    indent = match.group(1)
    injection = f'\n{indent}<link rel="stylesheet" href="{CSS_HREF}" />'
    updated = content[:match.end()] + injection + content[match.end():]

    directory = os.path.dirname(INDEX_HTML)
    fd, temporary = tempfile.mkstemp(prefix="index.html.", dir=directory, text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(updated)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, os.stat(INDEX_HTML).st_mode & 0o7777)
        os.replace(temporary, INDEX_HTML)
    except OSError as error:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise SystemExit(f"Cannot update Cockpit system overview page: {error}")


if __name__ == "__main__":
    main()
