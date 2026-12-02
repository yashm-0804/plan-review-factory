"""Writes the pieces of HTML the demo page shows for a model's results and for the comparison report.

What this does: turns a model's answers and the comparison numbers into HTML text. Every piece of text that came from a model or from an error is passed through html.escape first, because model replies are untrusted.
What it reads: the demo's question items, one model's response rows, and the report data from reportdata.py.
What it writes: nothing; it returns HTML strings that server.py sends to the page.
"""

from __future__ import annotations

from html import escape as e
from urllib.parse import quote


def pct(cell: dict) -> str:
    return "n/a" if cell["acc"] is None else f"{cell['acc'] * 100:.0f}% ({cell['correct']}/{cell['n']})"


def bar(cell: dict) -> str:
    w = 0 if cell["acc"] is None else round(cell["acc"] * 100)
    return f'<div class="bar" aria-hidden="true"><div class="fill" style="width:{w}%"></div></div>'


def value_text(v) -> str:
    return ", ".join(v) if isinstance(v, list) else str(v)


def model_fragment(items: list[dict], snap: dict, rows: dict, errors: dict, run_id: str) -> str:
    head = f'<h3 class="detail-title">{e(snap["label"])} <small>({e(snap["ref"])})</small></h3>'
    if snap["state"] == "failed":
        head += f'<p class="err">{e(snap["message"])}</p>'
    elif snap["message"]:
        head += f'<p class="warn">{e(snap["message"])}</p>'
    parts = [head, f'<p class="detail-sub">{snap["answered"]} answered out of {len(items)} questions.</p>']
    for it in items:
        iid = it["item_id"]
        row = rows.get(iid)
        img = f'/files/{quote(run_id)}/{quote(it["image"])}'
        opts = "".join(f"<li>{e(o['letter'])}. {e(value_text(o['value']))}</li>" for o in it["options"])
        if row:
            ok = row["correct"]
            verdict = f'<b class="verdict {"ok" if ok else "bad"}">{"RIGHT" if ok else "WRONG"}</b>'
            given = f"{e(row['parsed_letter'] or '(none)')} ({e(row['parse_status'])})"
            text = row["raw_text"] or ""
            only_answer = len([ln for ln in text.splitlines() if ln.strip()]) <= 1
            note = ('<p class="warn"><small>This saved reply has no reasoning: it was recorded with the answer-only prompt, or the model '
                    'gave only the answer line.</small></p>') if only_answer else ""
            reply = f'<details open><summary>Model\'s reasoning and answer</summary><pre>{e(text)}</pre>{note}</details>'
        else:
            verdict = '<b class="verdict bad">NO ANSWER</b>'
            given = e(errors.get(iid, "not asked yet"))
            reply = ""
        parts.append(
            f'<div class="q"><a class="qimg" href="{e(img)}" target="_blank" rel="noopener"><img class="thumb zoom" src="{e(img)}" alt="plan {e(it["plan_id"])}" title="Click to see full size"></a>'
            f'<div class="qbody"><p class="qid"><b>{e(iid)}</b> <small>{e(it["qtype"])}</small></p><p class="qtext">{e(it["question"])}</p><ul class="opts">{opts}</ul>'
            f'<p class="given">Model answered: {given}. Right answer: {e(it["answer_letter"])} ({e(value_text(it["answer_value"]))}). {verdict}</p>{reply}</div></div>')
    return "".join(parts)


def report_fragment(data: dict) -> str:
    models, qtypes = data["models"], data["qtypes"]
    cols = "".join(f'<th scope="col">{e(m["label"])}</th>' for m in models)
    out = [f'<h3>Accuracy per question type</h3><p class="detail-sub">{data["n_items"]} questions, {data["n_pairs"]} whole minimal pairs. '
           'Bars show the share right. Questions a model could not answer are not counted.</p>',
           f'<div class="tablewrap"><table><tr><th scope="col">Question type</th>{cols}</tr>']
    for q in qtypes:
        cells = "".join(f"<td>{e(pct(m['per_type'][q]))}{bar(m['per_type'][q])}</td>" for m in models)
        out.append(f"<tr><td>{e(data['qtype_labels'][q])}</td>{cells}</tr>")
    cells = "".join(f"<td><b>{e(pct(m['overall']))}</b>{bar(m['overall'])}</td>" for m in models)
    out.append(f"<tr><td><b>Overall</b></td>{cells}</tr>")
    out.append("<tr><td>Answered</td>" + "".join(f"<td>{m['answered']} of {m['asked']}</td>" for m in models) + "</tr></table></div>")
    out.append('<h3>Minimal pairs</h3><p class="detail-sub">Each pair is the same plan twice: one half where the door is open or the rule is met, one half where '
               'the door is locked or the rule fails. A model that really reads the drawing should get both halves right.</p>')
    out.append(f'<div class="tablewrap"><table><tr><th scope="col"><span class="sr">Half</span></th>{cols}</tr>')
    for label, key in (("Open / pass half", "open"), ("Locked / fail half", "locked")):
        out.append(f"<tr><td>{label}</td>" + "".join(f"<td>{e(pct(m['pairs'][key]))}{bar(m['pairs'][key])}</td>" for m in models) + "</tr>")
    out.append("<tr><td>Both halves right</td>" + "".join(
        f"<td>{m['pairs']['both_right']} of {m['pairs']['whole_pairs']} pairs</td>" for m in models) + "</tr></table></div>")
    for m in models:
        if m["state"] == "failed":
            out.append(f'<p class="err">{e(m["label"])}: {e(m["message"])}</p>')
    out.append("<p><small>These plans are generated fresh; the full run's answers are pixel-checked separately by <code>prf validate</code>. "
               "This small set is not pixel-validated.</small></p>")
    return "".join(out)
