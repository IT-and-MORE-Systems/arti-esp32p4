"""Bounded Npcap capture on the selected pre-ICS Wi-Fi Direct virtual adapter."""
from pathlib import Path
import re
import signal
import subprocess
import time
import uuid


def process_interval(proc):
    """Kernel creation and exit FILETIME values for this completed recorder."""
    import ctypes
    from ctypes import wintypes
    times = [wintypes.FILETIME() for _ in range(4)]
    if not ctypes.windll.kernel32.GetProcessTimes(wintypes.HANDLE(int(proc._handle)),
            *(ctypes.byref(t) for t in times)):
        return None
    return [((t.dwHighDateTime << 32) + t.dwLowDateTime)/10_000_000 - 11644473600
            for t in times[:2]]


def capture_index(binary, guid):
    """Resolve the current ordinal without exposing the adapter GUID in argv."""
    inventory = subprocess.check_output([str(binary), "-D"], timeout=8)
    expected = (r"\Device\NPF_" + "{" + str(guid) + "}").lower().encode()
    matches = [number for number, name in re.findall(rb"(?m)^(\d+)\. (\S+)", inventory)
               if name.lower() == expected]
    if len(matches) != 1:
        raise ValueError("ambiguous capture interface")
    return matches[0].decode("ascii")


class HotspotCapture:
    def __init__(self, guid, folder):
        self.guid = uuid.UUID(guid.strip("{}"))
        self.output = folder / "hotspot.pcapng"
        self.log = folder / "dumpcap.stderr"
        self.drops = None
        self.continuous = False

    def __enter__(self):
        binary = Path("C:/Program Files/Wireshark/dumpcap.exe")
        interface = capture_index(binary, self.guid)
        with self.log.open("xb") as err:
            self.clocks = {}
            self.stamp("recorder_start")
            self.proc = subprocess.Popen(
                [str(binary), "-i", interface, "-s", "0", "-a", "duration:480",
                 "-w", str(self.output)], stderr=err, stdout=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
        try:
            with (self.output.parent / "tether.stderr").open("xb") as err:
                self.monitor = subprocess.Popen(
                    ["powershell.exe","-NoProfile","-NonInteractive","-File",
                     str(Path(__file__).with_name("hotspot_observe.ps1")), str(self.output.parent)],
                    stdout=subprocess.DEVNULL, stderr=err)
        except BaseException:
            self.proc.kill()
            self.proc.wait(5)
            raise
        history = self.output.parent / "tether.jsonl"
        deadline = time.monotonic() + 10
        while self.alive() and time.monotonic() < deadline:
            if history.exists() and history.stat().st_size and self.output.is_file() and b"File:" in self.log.read_bytes():
                self.ready_at = self.stamp("ready")
                return self
            time.sleep(.05)
        self.close()
        raise ValueError("hotspot capture did not acknowledge readiness")

    def stamp(self, phase):
        # Wall time binds pcap timestamps. Monotonic time measures process life.
        wall = time.time()
        self.clocks[phase] = [wall, time.monotonic()]
        return wall

    def alive(self):
        return self.proc.poll() is None and self.monitor.poll() is None

    def close(self):
        (self.output.parent / "observer.stop").touch()
        try:
            self.monitor.wait(4)
        except subprocess.TimeoutExpired:
            self.monitor.kill()
            self.monitor.wait()
        if self.proc.poll() is None:
            try:
                self.proc.send_signal(signal.CTRL_BREAK_EVENT)
                self.proc.wait(10)
            except (OSError, subprocess.TimeoutExpired):
                self.proc.kill()
                self.proc.wait(5)
                return
        rows = re.findall(rb"Packets received/dropped on interface [^\r\n]*?: (\d+)/(\d+) ", self.log.read_bytes())
        if len(rows) == 1 and self.proc.returncode == 0:
            self.drops = int(rows[0][1])

    def __exit__(self, kind, value, trace):
        live = self.alive()
        self.close()
        self.stamp("recorder_stopped")
        self.process_wall = process_interval(self.proc)
        self.continuous = live and self.drops is not None
