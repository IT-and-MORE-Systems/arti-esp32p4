"""Mutation controls on the archived UART/ELF pairs. No device I/O."""
import argparse
import json
from pathlib import Path
from replay import HERE, replay, validate

def reject(name, operation):
    try:
        operation()
    except (ValueError, KeyError, IndexError):
        print(f"PASS rejected {name}")
    else:
        raise AssertionError(f"accepted {name}")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("images",type=Path)
    args=parser.parse_args()
    evidence=HERE/"evidence"
    pos=(evidence/"ordinary.raw").read_bytes()
    neg=(evidence/"fault.raw").read_bytes()
    ordinary=args.images/"ordinary"
    fault=args.images/"fault"
    for mode,img,raw in [("ordinary",ordinary,pos),("fault",fault,neg)]:
        assert replay(mode,img,raw)==json.loads((evidence/f"{mode}-verdict.json").read_text())
        print(f"PASS matched {mode}")
    installed=validate("ordinary",ordinary,(evidence/"installed.raw").read_bytes())
    assert installed==json.loads((evidence/"installed-verdict.json").read_text())
    assert installed["app_sha256"]==replay("ordinary",ordinary,pos)["app_sha256"]
    print("PASS installed readback boot")
    reject("wrong ELF",lambda:validate("ordinary",fault,pos))
    reject("incomplete finish",lambda:validate("ordinary",ordinary,pos[:pos.index(b'{"event":"result"')]))
    reject("inserted panic",lambda:validate("ordinary",ordinary,pos+b"Guru Meditation\n"))
    reject("second boot",lambda:validate("ordinary",ordinary,pos+pos))
    reject("fabricated success",lambda:validate("ordinary",ordinary,pos+pos[pos.index(b'SG27 {"event":"result"'):]))
    reject("missing consumer",lambda:validate("ordinary",ordinary,pos.replace(b'"sqlite_rng"',b'"unobserved"')))
    reject("reboot without fatal",lambda:validate("fault",fault,neg.replace(b"SG48 ENTROPY_FATAL",b"unexplained reset")))
    reject("missing hold",lambda:validate("fault",fault,neg.replace(b"FATAL_BOOT_HELD",b"unknown")))
    # A plausible altered counter passes bounds but fails the committed UART identity.
    replaced=pos.replace(b'"event":"getrandom04","value":1',b'"event":"getrandom04","value":2')
    assert pos!=replaced
    validate("ordinary",ordinary,replaced)
    reject("plausible fabricated counter",lambda:replay("ordinary",ordinary,replaced))

if __name__=="__main__":
    main()
