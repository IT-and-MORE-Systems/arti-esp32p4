"""Interpret one matched controller transcript. The caller verifies boot identity,
peer, capture and ordinary recovery separately before any case verdict.
"""
import json

from observe import ROW, decode


def interpret(raw, profile):
    requested = {"ps-min": 1, "ps-none": 0}[profile]
    policy = []
    sg64 = []
    for line in raw.splitlines():
        if line.startswith(b"SG64 "):
            sg64.append(line)
        if line.startswith(b'SG27 {"event":"rx68_'):
            try:
                row = json.loads(line[5:])
                if set(row) != {"event", "value"} or type(row["value"]) is not int:
                    raise ValueError
                policy.append((row["event"][5:], row["value"]))
            except (ValueError, KeyError, TypeError):
                policy.append(("invalid record", None))

    pos = 0
    evidence = {}
    issues = []
    result = dict(setup="UNKNOWN", attempted=None, exchange="UNKNOWN",
                  retirement="UNKNOWN", restoration="UNKNOWN", evidence=evidence,
                  expected_controller_rc=None, issues=issues)

    def take(name, *, allowed=None):
        nonlocal pos
        if pos == len(policy):
            raise ValueError(f"missing {name}")
        actual, value = policy[pos]
        if actual != name:
            raise ValueError(f"expected {name}, observed {actual}")
        pos += 1
        evidence[name] = value
        if allowed is not None and value not in allowed:
            raise ValueError(f"contradictory {name}")
        return value

    def parse():
        take("requested", allowed=(requested,))
        initial_rc = take("initial_rc")
        original = take("initial_mode") if initial_rc == 0 else None
        if original != 1:
            result.update(setup="REFUSED", attempted=False)
            take("restore", allowed=(0,))
            result.update(restoration="UNNEEDED", expected_controller_rc=75)
            return
        set_rc = take("set_rc")
        confirmed = False
        if set_rc == 0 and take("check_rc") == 0:
            confirmed = take("check_mode") == requested
        probe = 76
        if confirmed:
            result["setup"] = "VERIFIED"
            exchange = take("exchange_rc", allowed=(-1, 0, 71, 72, 73))
            result.update(attempted=True, exchange={-1:"UNKNOWN", 0:"PASS"}.get(exchange,"FAIL"))
            probe = take("probe_rc", allowed=(0, 65, 70, 71, 72, 73))
            if probe != 65 and exchange != (-1 if probe == 70 else probe):
                issues.append("pre-close exchange and returned probe result disagree")
            retired = take("retired", allowed=(int(probe != 65),))
            result["retirement"] = "RESOLVED" if retired else "UNRESOLVED"
        else:
            result.update(setup="REFUSED", attempted=False)
        restore_set = take("restore_set_rc")
        restore_get = take("restore_get_rc")
        mode = take("restore_mode") if restore_get == 0 else None
        restored = restore_set == 0 and restore_get == 0 and mode == original
        take("restore", allowed=(1 if restored else 2,))
        result["restoration"] = "VERIFIED" if restored else "UNVERIFIED"
        result["expected_controller_rc"] = probe if restored or probe == 65 else 77

    try:
        parse()
        if pos < len(policy):
            issues.append("duplicate or unexpected trailing policy event")
    except ValueError as exc:
        issues.append(str(exc))

    # RX_RESULT includes worker completion. SG64 stage gaps remain independent
    # of control telemetry, the pre-close result, and ordinary board recovery.
    result["sg64"] = None
    if sg64:
        if result["attempted"] is False:
            issues.append("SG64 activity on refused setup")
        try:
            result["sg64"] = decode(b"\n".join(sg64), profile)
        except ValueError as exc:
            issues.append(str(exc))
        values = [int(m[4]) for line in sg64 if (m := ROW.fullmatch(line))
                  and int(m[2]) == 22]
        if "probe_rc" in evidence and values != [evidence["probe_rc"]]:
            issues.append("missing, duplicate or contradictory SG64 RX_RESULT")
    elif result["attempted"] is True:
        issues.append("missing SG64 transcript")
    return result
