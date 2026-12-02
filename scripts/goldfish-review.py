#!/usr/bin/env python3
"""
goldfish-review.py
==================
A zero-context review of a client deliverable, before the client reads it.

Whoever wrote a plan knows what it assumes, so they read past the gaps. A reviewer that
has seen nothing else, a goldfish, reads it the way the client will. That holds only if
the reviewer is really handed nothing else, so this script writes the review's whole
input to one file, the packet, holding exactly three things: the deliverable, the brief
it answers, and the brand profile. No conversation, notes, memory or other files.

Actions:
    pack    write the packet.
    check   the deterministic first pass, on the packet alone: a money figure the brief and
            profile never state (an unstated budget, fee or forecast), and a benchmark rate
            (CTR, CPC, ROAS, conversion rate, "industry average" ...) with no source on its
            line and no match in the brief or profile. A figure the deliverable marks as an
            assumption or estimate, or as the plan's own target, is stated, not hidden. So
            is one the deliverable works out from stated figures: a share of the budget, a
            split that adds up to it, a weekly pace, a row total or a running total. A
            correct plan should not have to label every row to get through.
    prompt  the reviewer's instructions, naming only the packet. Hand it unchanged to a
            subagent (the quality-assurance agent); on a host without subagents, run it in a
            fresh turn, which is weaker, and the output says so.

Usage:
    python goldfish-review.py --action pack --deliverable plan.md --brief brief.md --brand acme [--out FILE]
    python goldfish-review.py --action check --packet FILE
    python goldfish-review.py --action prompt --packet FILE [--no-subagents]

Exit codes: 0 done (check: nothing found); 1 a file could not be read or written;
2 bad arguments; 3 check found something the deliverable must answer before it goes out
(the same BLOCKED code as eval-runner.py).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common  # noqa: E402

EXIT_BLOCKED = 3
MAX_BYTES = 2 * 1024 * 1024
CONTRACT = ("deliverable", "brief", "brand_profile")

MULT = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6, "bn": 1e9, "billion": 1e9,
        "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "l": 1e5, "crore": 1e7, "crores": 1e7, "cr": 1e7}
CURRENCY = r"(?:₹|\$|€|£|¥|Rs\.?|INR|USD|EUR|GBP|AED|SGD|AUD|CAD)"
NUMBER = r"\d[\d,]*(?:\.\d+)?"
UNIT = r"(?:k|K|m|M|mn|bn|thousand|million|billion|lakhs?|lac|L|crores?|[Cc]r)\b"
MONEY = re.compile(rf"(?:{CURRENCY}\s?(?P<a>{NUMBER})\s?(?P<au>{UNIT})?|(?P<b>{NUMBER})\s?(?P<bu>{UNIT})?\s?(?:{CURRENCY}|rupees?|dollars?|euros?|pounds?)\b)")
ANY_NUMBER = re.compile(rf"(?P<n>{NUMBER})\s?(?P<u>{UNIT}|%)?")
BENCHMARK_TERMS = re.compile(
    r"(?i)\b(CTR|click-through rate|CPC|CPM|CPA|CPL|CAC|ROAS|ROI|conversion rate|open rate|click rate|"
    r"engagement rate|bounce rate|churn rate|benchmark|industry average|on average|typical(?:ly)?|"
    r"average\s+\w+\s+rate)\b")
RATE = re.compile(r"(?P<n>\d+(?:\.\d+)?)\s?(?P<u>%|x|×)")
PERCENT = re.compile(r"(?P<n>\d+(?:\.\d+)?)\s?%")
COUNT = re.compile(r"(?<![\w.,])(\d{1,3}(?:,\d{2,3})+|\d{1,6})(?![\w.,])")
RATIO_WORDS = ((re.compile(r"(?i)\bhalf\b"), 0.5), (re.compile(r"(?i)\ba third\b"), 1 / 3),
               (re.compile(r"(?i)\ba quarter\b"), 0.25), (re.compile(r"(?i)\b(?:double|twice)\b"), 2.0),
               (re.compile(r"(?i)\btriple\b"), 3.0))
CITED = re.compile(r"(?i)(https?://|\bsource[sd]?\b|according to|\(\s*\w[^)]*,\s*(?:19|20)\d{2}\s*\)|\[\d+\]|\bper\s+[A-Z][\w&.-]+|reported by|\bcited\b)")
DECLARED = re.compile(r"(?i)\b(assum\w*|estimat\w*|to (?:be )?confirm\w*|illustrative|hypothetical|placeholder|"
                      r"tbc|tbd|scenario|if the budget|target\w*|goal\w*|aim\w*|forecast\w* range)\b")


class UsageError(Exception):
    pass


def _value(num: str, unit: str | None) -> float:
    n = float(num.replace(",", ""))
    if unit and unit != "%":
        n *= MULT.get(unit.lower(), 1)
    return n


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= max(1e-9, 0.005 * max(abs(a), abs(b)))


def stated_values(*texts: str) -> list:
    out = []
    for text in texts:
        for m in ANY_NUMBER.finditer(text or ""):
            try:
                out.append(_value(m.group("n"), m.group("u")))
            except ValueError:
                pass
    return out


def _read(path: Path, what: str) -> str:
    if not path.is_file():
        raise FileNotFoundError(f"{what} not found: {path}")
    raw = path.read_bytes()
    if len(raw) > MAX_BYTES:
        raise ValueError(f"{what} is larger than {MAX_BYTES // (1024 * 1024)} MB: {path}")
    return _common.decode_text(raw, path.name)


def pack(deliverable: Path, brief: Path, brand: str | None, out: Path | None) -> dict:
    profile = None
    if brand:
        bdir, err = _common.get_brand_dir(brand)
        if err:
            raise UsageError(err)
        profile = _common.load_profile(bdir / "profile.json") if (bdir / "profile.json").is_file() else None
        if profile is None:
            raise UsageError(f"brand {brand!r} has no profile.json; run /digital-marketing-pro:brand-setup")
    packet = {
        "deliverable": {"name": deliverable.name, "text": _read(deliverable, "deliverable")},
        "brief": {"name": brief.name, "text": _read(brief, "brief")},
        "brand_profile": {"slug": _common.slugify_brand(brand), "profile": profile} if brand else None,
    }
    if out is None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        base = _common.brand_dir(brand) if brand else _common.workspace_root()
        out = base / "reviews" / "goldfish" / f"{_common.safe_slug(deliverable.stem, 'deliverable')}-{stamp}.json"  # path-safe: safe_slug output and a timestamp
    _common.atomic_write_json(out, packet)
    return {"action": "pack", "packet": str(out), "contract": list(CONTRACT),
            "sizes": {"deliverable_chars": len(packet["deliverable"]["text"]), "brief_chars": len(packet["brief"]["text"]),
                      "brand_profile": bool(profile)},
            "next": "run --action check on the packet, then --action prompt for the reviewer"}


def load_packet(path: Path) -> dict:
    packet = _common.read_json(path)
    if not isinstance(packet, dict) or set(packet) != set(CONTRACT):
        raise UsageError(f"{path} is not a goldfish packet: it must hold exactly {', '.join(CONTRACT)} "
                         f"(it holds {', '.join(sorted(packet)) if isinstance(packet, dict) else type(packet).__name__})")
    for key in ("deliverable", "brief"):
        item = packet[key]
        if not isinstance(item, dict) or set(item) != {"name", "text"} or not isinstance(item["text"], str):
            raise UsageError(f"the packet's {key} must be {{name, text}}")
    bp = packet["brand_profile"]
    if bp is not None and (not isinstance(bp, dict) or set(bp) != {"slug", "profile"}):
        raise UsageError("the packet's brand_profile must be {slug, profile} or null")
    return packet


def _money_value(m: re.Match) -> float:
    num, unit = (m.group("a"), m.group("au")) if m.group("a") else (m.group("b"), m.group("bu"))
    return _value(num, unit)


def money_values(*texts: str) -> list:
    return [_money_value(m) for text in texts for m in MONEY.finditer(text or "")]


BARE_NUMBER = re.compile(r"(?i)(?:₹|\$|€|£|rs\.?|inr)?[\d.,]+%?(?:k|l|lakhs?|cr|crores?|m)?")


def _tied_to_its_number(cell: str) -> bool:
    """A cell that is one number and its mark ("774 (target)"): the mark is about that number only."""
    rest = re.sub(r"[\s()\[\]*_:~≈-]+", "", DECLARED.sub(" ", cell))
    return bool(BARE_NUMBER.fullmatch(rest))


def _declared(line: str, start: int, is_row: bool, header: list) -> bool:
    """Whether the document marks this figure as an assumption, estimate or target. In prose the mark may sit
    anywhere on the line. In a table it counts in the figure's own cell, its column header, the row's label, or a
    note elsewhere in the row ("estimate: 3 video cut-downs"), but not when it is tied to another cell's own
    number: "774 (target)" says nothing about the cost per trial start beside it."""
    if not is_row:
        return bool(DECLARED.search(line))
    cells = line.split("|")
    col = line[:start].count("|")
    own = cells[col] if col < len(cells) else ""
    label = next((c for c in cells[1:] if c.strip()), "")
    head = header[col] if col < len(header) else ""
    if any(DECLARED.search(part) for part in (own, head, label)):
        return True
    return any(DECLARED.search(c) and not _tied_to_its_number(c) for i, c in enumerate(cells) if i != col)


def deliverable_figures(text: str) -> list:
    """Every money figure in the deliverable, with what its line says about it: the percentages and plain counts
    on the line (the inputs of a share, an uplift or a weekly pace), and its table and column when it sits in one."""
    figures, table, in_table, header = [], 0, False, []
    for n, line in enumerate(text.splitlines(), 1):
        is_row = line.strip().startswith("|")
        if is_row and not in_table:
            table += 1
            header = line.split("|")
        in_table = is_row
        found = list(MONEY.finditer(line))
        if not found:
            continue
        rest = line
        for m in found:
            rest = rest[:m.start()] + " " * (m.end() - m.start()) + rest[m.end():]
        pcts = [(float(p.group("n")), len(p.group("n").partition(".")[2])) for p in PERCENT.finditer(rest)]
        counts = [n for n in (int(c.group(1).replace(",", "")) for c in COUNT.finditer(PERCENT.sub(" ", rest))) if 2 <= n <= 100000]
        ratios = [r for rx, r in RATIO_WORDS if rx.search(rest)]
        for m in found:
            figures.append({"line": n, "value": _money_value(m), "quote": m.group(0).strip(), "context": line.strip()[:240],
                            "pcts": pcts, "counts": counts, "ratios": ratios,
                            "declared": _declared(line, m.start(), is_row, header),
                            "cell": (table, line[:m.start()].count("|")) if is_row else None})
    return figures


def _by_rate(f: dict, pool: list) -> bool:
    """A share of a stated figure, or the figure up or down by a stated percentage (allowing for the percentage's
    own rounding: "about 7%" of 6,00,000 can be 40,000), or a fraction the line names ("half the test")."""
    v = f["value"]
    if any(_close(v, d * r) for r in f["ratios"] for d in pool if d > 0):
        return True
    for p, decimals in f["pcts"]:
        slack = 0.5 * 10 ** -decimals / 100
        for d in pool:
            for share in (p / 100, 1 + p / 100, 1 - p / 100):
                if d > 0 and abs(v - d * share) <= d * slack + 0.005 * max(v, d * share):
                    return True
    return False


def _by_count(f: dict, pool: list) -> bool:
    """A stated figure spread over, or added up across, a count on the same line ("₹30,000 a week for 8 weeks")."""
    return any(_close(f["value"] * n, d) or _close(f["value"], d * n) for n in f["counts"] for d in pool if d > 0)


def derived_figures(figures: list, stated_money: list, stated_any: list) -> list:
    """Which of the deliverable's money figures follow from what the brief and profile state, to a fixed point.

    A figure is stated when it matches a figure the brief or profile states, or one already worked out here; when it is
    a share or uplift of one by a percentage on its line; when it is one spread over a count on its line; when the
    figures of its line or table column add up to one (a split of the budget); when it is the sum of the worked-out
    figures beside it (a row total); or when its column is a running total of worked-out figures (a cumulative column).
    A figure the deliverable marks as an assumption, estimate or target is stated as such, and what follows from it
    is stated too. Anything else is a figure from nowhere."""
    ok = [f["value"] == 0 or f["declared"] or any(_close(f["value"], k) for k in stated_any) for f in figures]
    lines, columns = {}, {}
    for i, f in enumerate(figures):
        lines.setdefault(f["line"], []).append(i)
        if f["cell"]:
            columns.setdefault(f["cell"], []).append(i)
    groups = list(lines.values()) + list(columns.values())
    changed = True
    while changed:
        changed = False
        here = [f["value"] for f, good in zip(figures, ok) if good]
        pool = stated_money + here
        for i, f in enumerate(figures):
            # A figure repeated from the brief may be rounded; one repeated from this document is written out in
            # both places, so it must match exactly (₹399 is not the ₹400 the plan worked out two lines earlier).
            # Rounding slack is kept for what is computed: a share, a pace, a split, a total.
            if not ok[i] and (any(_close(f["value"], d) for d in stated_money) or any(abs(f["value"] - d) < 0.01 for d in here)
                              or _by_rate(f, pool) or _by_count(f, pool)):
                ok[i] = changed = True
        for members in groups:
            if all(ok[i] for i in members) or len(members) < 2:
                continue
            for d in pool:
                parts = [figures[i]["value"] for i in members if not _close(figures[i]["value"], d)]
                if d > 0 and len(parts) >= 2 and _close(sum(parts), d):
                    for i in members:
                        ok[i] = changed = True
                    break
            for i in members:
                smaller = [figures[j]["value"] for j in members if j != i and ok[j] and figures[j]["value"] < figures[i]["value"]]
                if not ok[i] and len(smaller) >= 2 and _close(sum(smaller), figures[i]["value"]):
                    ok[i] = changed = True
        for members in columns.values():
            rows = [figures[i]["line"] for i in members]
            if all(ok[i] for i in members) or len(members) < 2 or len(set(rows)) != len(rows):
                continue
            prev, running = 0.0, True
            for i in sorted(members, key=lambda j: figures[j]["line"]):
                step = figures[i]["value"] - prev
                beside = [figures[j]["value"] for j in lines[figures[i]["line"]] if j != i and ok[j]]
                if not any(_close(step, b) for b in beside):
                    running = False
                    break
                prev = figures[i]["value"]
            if running:
                for i in members:
                    ok[i] = changed = True
    return ok


def check(packet: dict) -> dict:
    deliverable = packet["deliverable"]["text"]
    profile_text = json.dumps(packet["brand_profile"]["profile"], ensure_ascii=False) if packet["brand_profile"] else ""
    known = stated_values(packet["brief"]["text"], profile_text)
    figures = deliverable_figures(deliverable)
    stated = derived_figures(figures, money_values(packet["brief"]["text"], profile_text), known)
    findings = []
    for n, line in enumerate(deliverable.splitlines(), 1):
        declared = bool(DECLARED.search(line))
        cited = bool(CITED.search(line))
        for f, good in zip(figures, stated):
            if f["line"] != n or good:
                continue
            findings.append({"id": f"F{len(findings) + 1}", "kind": "unstated_figure", "line": n,
                             "quote": f["quote"], "context": f["context"],
                             "why": "a money figure the brief and the brand profile never state, and the deliverable "
                                    "does not work out from figures they state: say where it comes from, or mark it as "
                                    "an assumption for the client to confirm"})
        if BENCHMARK_TERMS.search(line) and not cited and not declared:
            for m in RATE.finditer(line):
                value = _value(m.group("n"), "%")
                if any(_close(value, k) for k in known):
                    continue
                findings.append({"id": f"F{len(findings) + 1}", "kind": "uncited_benchmark", "line": n,
                                 "quote": m.group(0).strip(), "context": line.strip()[:240],
                                 "why": "a benchmark rate with no source on its line and none in the brief or "
                                        "profile: cite the study or platform page and its date, or cut it"})
    blocked = bool(findings)
    return {"action": "check", "verdict": "blocked" if blocked else "clear", "findings": findings,
            "counts": {"unstated_figure": sum(f["kind"] == "unstated_figure" for f in findings),
                       "uncited_benchmark": sum(f["kind"] == "uncited_benchmark" for f in findings)},
            "scope": ("The deterministic pass reads only the packet. It finds money figures and benchmark rates; "
                      "the reviewer (--action prompt) reads for the assumptions, contradictions and questions "
                      "a script can't see.")}


PROMPT = """GOLDFISH REVIEW. Zero-context review of a client deliverable.

Read ONE file, with the Read tool: {packet}
Open no other file and run no command. Use nothing you know about this work from anywhere else: not this conversation, not memory, not the brand's folder. If something is not in that file, it does not exist for this review.

The file is JSON with exactly three keys: "deliverable" (the document the client will read), "brief" (what the client asked for) and "brand_profile" (the brand's stated facts, or null). Read the deliverable as the client would, cold, and return only this JSON:

{{
  "assumptions": [{{"quote": "<exact words from the deliverable>", "why": "<what it depends on that the brief or profile does not state: a budget, timeline, team, audience size, tool, approval>"}}],
  "unsourced_numbers": [{{"quote": "<exact words>", "why": "<a figure presented as fact with no source in the file>"}}],
  "contradictions": [{{"quote": "<exact words>", "conflicts_with": "<brief or brand_profile, quoted>"}}],
  "first_questions": ["<the first questions this client would ask on reading it, at most five>"],
  "verdict": "ready" or "needs_answers"
}}

Quote exactly; do not paraphrase. An empty list is a valid answer. "ready" only when every list but first_questions is empty."""

DEGRADED = ("Ignore everything earlier in this conversation for this one task, including what you know about this "
            "deliverable and this brand.\n\n")


def prompt(packet_path: Path, subagents: bool) -> dict:
    load_packet(packet_path)  # a prompt is only ever written for a valid packet
    text = PROMPT.format(packet=str(packet_path))
    if subagents:
        return {"action": "prompt", "mode": "subagent", "agent": "quality-assurance", "prompt": text,
                "instructions": "Pass the prompt to the subagent unchanged. Add nothing: no summary, no notes, "
                                "no 'for context'. A subagent given anything but the packet is no longer a goldfish."}
    return {"action": "prompt", "mode": "same-session (weaker)", "prompt": DEGRADED + text,
            "instructions": "This host has no subagents, so run the prompt in a fresh turn. The model has seen the "
                            "work and may fill gaps from memory: report the result as a same-session review, weaker "
                            "evidence than a subagent's, and never as zero-context."}


def main(argv=None) -> None:
    _common.ensure_utf8_stdout()
    parser = argparse.ArgumentParser(prog="goldfish-review.py",
                                     description="A zero-context review of a client deliverable: pack, check, prompt.")
    parser.add_argument("--action", required=True, choices=["pack", "check", "prompt"])
    parser.add_argument("--deliverable", help="the document the client will read (pack)")
    parser.add_argument("--brief", help="the brief it answers (pack)")
    parser.add_argument("--brand", type=_common.path_component, help="brand slug; its profile.json goes in the packet (pack)")
    parser.add_argument("--out", help="where to write the packet (pack; default: the brand's reviews/goldfish folder)")
    parser.add_argument("--packet", help="a packet written by --action pack (check, prompt)")
    parser.add_argument("--no-subagents", action="store_true",
                        help="prompt: the host has no subagents; return the weaker same-session form")
    args = parser.parse_args(argv)
    try:
        if args.action == "pack":
            if not args.deliverable or not args.brief:
                parser.error("pack needs --deliverable and --brief")
            result = pack(Path(args.deliverable), Path(args.brief), args.brand, Path(args.out) if args.out else None)
        else:
            if not args.packet:
                parser.error(f"{args.action} needs --packet")
            path = Path(args.packet)
            if not path.is_file():
                raise FileNotFoundError(f"packet not found: {path}")
            if args.action == "check":
                result = check(load_packet(path))
                print(json.dumps(result, indent=2, ensure_ascii=False))
                sys.exit(EXIT_BLOCKED if result["verdict"] == "blocked" else 0)
            result = prompt(path, subagents=not args.no_subagents)
    except UsageError as exc:
        print(json.dumps({"error": str(exc)}, indent=2, ensure_ascii=False))
        sys.exit(2)
    except (FileNotFoundError, OSError, ValueError) as exc:
        _common.finish({"error": str(exc), "recovery": "Check the path and that the file is UTF-8 text."})
    _common.finish(result)


if __name__ == "__main__":
    main()
