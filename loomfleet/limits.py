"""Operator policy. Zero removes a business ceiling, never a wire safety check."""

DEFAULTS = dict(
    grant_hours=24,
    phone_hours=24,
    phones=8,
    workers=0,
    parallel=0,
    files=50,
    file_bytes=256000,
    total_bytes=1048576,
    proposal_files=30,
    proposal_bytes=1048576,
    catalog=2500,
    queue_seconds=86400,
    invite_hours=24,
    search_hits=100,
    search_chars=500,
)
# Keep dates printable and integers lossless in the browser.
DATE_HOURS = 50_000_000
MAXIMUM = dict.fromkeys(("grant_hours", "phone_hours", "invite_hours"), DATE_HOURS)


def current(state):
    return DEFAULTS | state.get("limits", {})


def update(state, request):
    before = current(state)
    if "previous" in request and request["previous"] != before:
        raise ValueError("Limits changed in another tab. Reopen and try again.")
    values = request.get("values", {})
    if not isinstance(values, dict) or values.keys() - DEFAULTS.keys():
        raise ValueError("Unknown limit.")
    for name, value in values.items():
        low = 1 if name == "invite_hours" else 0
        high = MAXIMUM.get(name, 2**31 - 1)
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{name} must be an integer from {low} to {high}.")
    if values:
        state["limits"] = before | values
    return current(state)


def permits(value, ceiling):
    return not ceiling or value <= ceiling


def effective_files(state, saved=None):
    """Tightening takes effect immediately. Widening needs a fresh grant."""
    policy = current(state)
    old = DEFAULTS if saved is None else saved
    return {
        k: min(filter(None, (policy[k], old[k])), default=0)
        for k in ("files", "file_bytes", "total_bytes")
    }


def grant_active(grant, now):
    expiry = grant.get("expires")
    if expiry is None:
        return grant.get("permanent") is True
    return type(expiry) is int and expiry > now
