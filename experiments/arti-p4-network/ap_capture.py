"""Private, bounded tcpdump stream via an enrolled SSH alias and trusted host key."""
import re
import subprocess
import threading
import time


class Capture:
    def __init__(self, alias, interface, output):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", alias):
            raise ValueError("use an enrolled AP SSH alias")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]*", interface):
            raise ValueError("select the inventoried AP capture interface")
        self.output = output
        self.alias = alias
        self.interface = interface
        self.ready = threading.Event()
        self.drops = None

    def __enter__(self):
        # The AP watchdog bounds even an abandoned SSH client. Signal only our child.
        script = f"""
if pidof tcpdump >/dev/null 2>&1; then exit 78; fi
LC_ALL=C tcpdump -n -s 0 -U -i {self.interface} -w - & p=$!
exec 3<&0
(read stop <&3; kill -INT "$p") >/dev/null 2>&1 & reader=$!
(sleep 495; kill -INT "$p") </dev/null >/dev/null 2>&1 3<&- & watchdog=$!
wait "$p"; rc=$?
kill "$watchdog" "$reader" 2>/dev/null
exit "$rc"
"""
        with self.output.open("xb") as out:
            self.proc = subprocess.Popen(["ssh","-T","-oBatchMode=yes","-oStrictHostKeyChecking=yes",
                                          "-oConnectTimeout=5", self.alias, script],
                                         stdin=subprocess.PIPE, stdout=out, stderr=subprocess.PIPE)
        def monitor():
            with self.output.with_suffix(".stderr").open("xb") as log:
                for line in self.proc.stderr:
                    log.write(line)
                    if b"listening on " in line:
                        self.ready.set()
                    match = re.fullmatch(rb"(\d+) packets? dropped by kernel\s*", line)
                    if match:
                        self.drops = int(match[1])
        self.thread = threading.Thread(target=monitor)
        self.thread.start()
        if not self.ready.wait(12) or self.proc.poll() is not None:
            self.close()
            raise ValueError("AP capture did not acknowledge readiness")
        self.ready_at = time.time()
        return self

    def alive(self):
        return self.proc.poll() is None and self.drops is None

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=8)
        except (BrokenPipeError, subprocess.TimeoutExpired):
            self.proc.kill()
            self.proc.wait()
        finally:
            self.thread.join(3)
            self.proc.stderr.close()

    def __exit__(self, kind, value, trace):
        ended_early = not self.alive()
        self.close()
        self.continuous = not (ended_early or self.proc.returncode or self.thread.is_alive())



class ConsoleCapture:
    """Private handoff for a UI-managed AP capture. The operator owns start/stop/export."""
    def __init__(self, folder):
        import uuid
        self.folder = folder
        self.output = folder / "ap.pcap"
        self.token = uuid.uuid4().hex
        self.drops = None

    def wait(self, name, seconds):
        import json
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            try:
                reply = json.loads((self.folder/name).read_bytes())
            except (FileNotFoundError, ValueError):
                time.sleep(.2)
                continue
            if reply.get("token") != self.token:
                raise ValueError("observer handoff mismatch")
            return reply
        raise TimeoutError("observer handoff expired")

    def __enter__(self):
        (self.folder/"capture-request").write_text(self.token)
        reply = self.wait("ready.json", 90)
        if reply.get("continuous") is not True:
            raise ValueError("observer not ready")
        self.ready_at = time.time()
        return self

    def alive(self):
        return not (self.folder/"stopped.json").exists()

    def __exit__(self, kind, value, trace):
        still_live = self.alive()
        (self.folder/"stop-request").write_text(self.token)
        try:
            reply = self.wait("stopped.json", 90)
        except (ValueError, TimeoutError):
            reply = {}
        self.drops = reply.get("drops")
        self.continuous = still_live and reply.get("continuous") is True and self.output.is_file()
