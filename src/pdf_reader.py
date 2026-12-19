"""Print the text of the PDF on standard input as JSON. With the argument "first", only of its first page.

It runs as a process of its own, with limits for time and memory (see read_pages in src/pdf_utils.py).
"""

import json
import sys

import pymupdf

MAX_MEMORY = 1024**3
MAX_CHARS = 4_000_000  # usually more than MAX_UPLOAD_CHUNKS passages hold

if sys.platform == "linux":
    import resource

    resource.setrlimit(resource.RLIMIT_AS, (MAX_MEMORY, MAX_MEMORY))

pymupdf.set_messages(stream=sys.stderr)  # its warnings do not belong in the result

pages: list[str] = []
chars = 0
with pymupdf.open(stream=sys.stdin.buffer.read(), filetype="pdf") as doc:
    for page in doc:
        pages.append(page.get_text("text").strip()[:MAX_CHARS])
        chars += len(pages[-1])
        if "first" in sys.argv or chars > MAX_CHARS:
            break
json.dump(pages, sys.stdout)
