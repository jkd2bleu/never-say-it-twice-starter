"""Turn a failed test log into GitHub annotations (readable without signing in): one per failing test."""
import re
import sys

text = open(sys.argv[1], encoding="utf-8", errors="replace").read()
blocks = re.split(r"\n={20,}\n", text)
found = [b for b in blocks if b.startswith(("FAIL:", "ERROR:"))]
if not found:  # not a unittest log (the smoke test): show its last lines
    found = ["\n".join(text.strip().splitlines()[-40:])]


def esc(s):
    return s.replace("%", "%25").replace("\r", "").replace("\n", "%0A")


for b in found[:20]:
    title = b.splitlines()[0][:120]
    body = b.split("-" * 70, 1)[-1].strip()[-3500:]
    print("::error title=%s::%s" % (esc(title).replace(",", " ").replace("::", " "), esc(body)))
