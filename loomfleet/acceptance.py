"""Controller-side checks for model answers and text deliveries.

An exact quote is evidence that a string exists in the selected snapshot.
It cannot establish that the worker correctly interpreted the source.
"""

import unicodedata

from . import filepolicy
from . import mesh as m


def options(data, mode, root, inputs):
    names = data.get("expected_files", [])
    phrases = data.get("required_text", [])
    extract = data.get("extract", False)
    m.check(
        isinstance(names, list)
        and m.limits.permits(len(names), m.limits.current(m.S)["proposal_files"])
        and all(m.valid(name) for name in names)
        and len({filepolicy.normalize(name) for name in names}) == len(names),
        "Specify distinct permitted text paths within the proposal limit.",
    )
    m.check(
        isinstance(phrases, list)
        and len(phrases) <= 20
        and all(isinstance(s, str) and s.strip() and len(s) <= 500 for s in phrases),
        "Use up to 20 non-empty required phrases of at most 500 characters.",
    )
    m.check(
        not names or mode in ("team", "single"),
        "Expected output files require a team or single task.",
    )
    m.check(
        type(extract) is bool and (not extract or (mode == "report" and inputs)),
        "For exact extraction, choose a report and at least one text file.",
    )
    m.check(
        not phrases or mode in ("report", "team", "single"),
        "Required text applies to model tasks.",
    )
    for name in names:
        target = m.safe(root, name)
        m.check(
            name in inputs or not target.exists(),
            "Select existing output files as inputs before replacing them.",
        )
    return dict(
        expected_files=names,
        required_text=list(dict.fromkeys(phrases)),
        extract=extract,
    )


def rules(r):
    return {
        key: r[key]
        for key in ("expected_files", "required_text", "extract")
        if r.get(key)
    }


def files_allowed(r, edits):
    allowed = r.get("expected_files")
    if allowed:
        m.check(
            set(edits).issubset(allowed),
            "Unexpected output. Deliver only the requested files.",
        )


def normalize(text):
    return "".join(
        x for x in unicodedata.normalize("NFKC", text).casefold() if x.isalnum()
    )


def verify(r, base, edits, answer):
    """Validate the full assembled result before the review stage."""
    names = r.get("expected_files", [])
    phrases = r.get("required_text", [])
    files_allowed(r, edits)
    if names:
        missing = set(names) - edits.keys()
        m.check(
            not missing, "Missing required files: " + ", ".join(sorted(missing))[:350]
        )
        m.check(
            all(edits[k].strip() for k in names),
            "Required output files must have content.",
        )
    evidence = {}
    if r["mode"] == "report":
        answer = answer.strip()
        m.check(answer, "No answer in report.")
        source = None
        for path, content in base.items():
            at = content.find(answer)
            if at >= 0:
                source = dict(
                    path=path,
                    line=content[:at].count("\n") + 1,
                    end_line=content[: at + len(answer)].count("\n") + 1,
                )
                break
        if r.get("extract"):
            m.check(
                source,
                "Return the exact value from the supplied text without paraphrasing.",
            )
        if source:
            evidence["source"] = source
        else:
            # Guard against a common small-model failure: echoing the instruction.
            plain = normalize(answer)
            goal = normalize(r["goal"])
            m.check(
                not (plain and plain in goal and (plain == goal or len(plain) >= 12)),
                "The report repeats the instruction. Provide the answer from the input.",
            )
    contents = list(edits.values()) or [answer]
    for index, term in enumerate(phrases):
        m.check(
            any(term in value for value in contents),
            f"Required text #{index + 1} is missing.",
        )
    if phrases:
        evidence["phrases"] = len(phrases)
    if names:
        evidence["outputs"] = len(names)
    if edits:
        evidence["digest"] = m.sha(m.dump(edits).encode())
    return evidence
