"""Interpret one matched controller transcript. The image identity and the
device terminal result are checked here against the packaged manifest and the
controller events. The caller verifies peer, capture and ordinary recovery
separately before any case verdict.

The runner stores the UART through its allowlist filter. That filter rewrites
the diagnostic boot record to {"boot_elf": ...} only for experiment 052 and
the terminal record to {"event": "result", ...}. Both raw and filtered forms
are accepted here.
"""
import json
import re

from observe import ROW, decode

DIGEST = re.compile(r"[0-9a-f]{64}")


def interpret(raw, profile, expected_elf):
    """expected_elf is the matched profile's ELF SHA-256 from artifacts.json."""
    requested = {"ps-min": 1, "ps-none": 0}[profile]
    if not DIGEST.fullmatch(expected_elf or ""):
        raise ValueError("expected ELF digest required")
    policy = []
    sg64 = []
    boots = []
    terminals = []
    storage = []
    for line in raw.splitlines():
        if line.startswith(b'SG27 {"event":"boot"'):
            try:
                row = json.loads(line[5:])
                boots.append((len(policy), row.get("experiment"), row.get("elf_sha256")))
            except (ValueError, UnicodeError):
                boots.append((len(policy), None, None))
        if line.startswith(b'{"boot_elf"'):  # Filtered form, emitted only for experiment 052.
            try:
                boots.append((len(policy), "052", json.loads(line)["boot_elf"]))
            except (ValueError, UnicodeError, KeyError):
                boots.append((len(policy), None, None))
        if line.startswith((b'SG27 {"event":"result"', b'{"event": "result"')):
            try:
                row = json.loads(line.removeprefix(b"SG27 "))
                rc, alloc = row.get("rc"), row.get("alloc_fail")
                terminals.append((len(policy), row.get("status"), rc if type(rc) is int else None,
                                  alloc if type(alloc) is int and alloc >= 0 else None))
            except (ValueError, UnicodeError):
                terminals.append((len(policy), None, None, None))
        if line.startswith(b'SG27 {"event":"storage_calls"'):
            try:
                value = json.loads(line[5:]).get("value")
                storage.append((len(terminals), value if type(value) is int else None))
            except (ValueError, UnicodeError):
                storage.append((len(terminals), None))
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
    result = dict(image="UNVERIFIED", setup="UNKNOWN", attempted=None, exchange="UNKNOWN",
                  retirement="UNKNOWN", restoration="UNKNOWN", evidence=evidence,
                  expected_controller_rc=None, device=None, terminal="MISSING", issues=issues)

    # Exactly one diagnostic boot, before any policy event, of the packaged image.
    if not boots:
        issues.append("missing boot identity")
    elif len(boots) > 1:
        issues.append("duplicate boot identity")
    elif boots[0][0] != 0:
        issues.append("boot identity after policy events")
    elif boots[0][1:] != ("052", expected_elf):
        issues.append("unexpected boot identity")
    else:
        result["image"] = "VERIFIED"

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

    # The device prints the controller result as its terminal rc, after every
    # policy event. Firmware contract (main.c): one storage_calls record, then
    # status PASS exactly when rc == 0, alloc_fail == 0 and storage_calls == 0,
    # otherwise FAIL. A deadline record carries no rc and no alloc_fail.
    if not terminals:
        issues.append("missing device result")
    elif len(terminals) > 1:
        issues.append("duplicate device result")
        result["terminal"] = "MISMATCH"
    else:
        at, status, rc, alloc = terminals[0]
        calls = storage[0][1] if len(storage) == 1 and storage[0][0] == 0 else None
        result["device"] = dict(status=status, rc=rc, alloc_fail=alloc, storage_calls=calls)
        expected = result["expected_controller_rc"]
        consistent = False
        if at != len(policy):
            issues.append("device result before the last policy event")
        if rc is None or alloc is None or status not in ("PASS", "FAIL"):
            issues.append("device deadline or invalid terminal record")
        elif calls is None:
            issues.append("missing, duplicate or late protected storage count")
        elif status != ("PASS" if rc == 0 and alloc == 0 and calls == 0 else "FAIL"):
            issues.append("contradictory device status")
        else:
            consistent = True
            if alloc or calls:
                issues.append("device allocation failure or protected storage call")
        matched = consistent and expected is not None and rc == expected and at == len(policy)
        result["terminal"] = "MATCH" if matched else "MISMATCH"
        if expected is not None and rc is not None and rc != expected:
            issues.append("device result disagrees with controller")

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
