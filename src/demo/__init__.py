"""The demo page: a small web page that generates plans, tests three models on them and compares the results.

What this does: groups the code behind `prf demo` (select.py picks the questions, testrun.py asks the models, reportdata.py compares them, pages.py writes the HTML pieces, server.py serves it all on this computer only).
What it reads: see each module; saved answers come from cache/ and from the committed samples/cache (so "replay only" works on a fresh clone with no keys).
What it writes: files under out/demo/ only, plus the usual reply cache under cache/.
"""
