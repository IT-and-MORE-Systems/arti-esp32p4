"""Exercise the actual C comparison with a scripted, ordered Hosted RPC seam."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from observe import receive

HERE = Path(__file__).resolve().parent
HEADER = """
typedef int esp_err_t;
typedef enum { WIFI_PS_NONE, WIFI_PS_MIN_MODEM, WIFI_PS_MAX_MODEM } wifi_ps_type_t;
#define ESP_OK 0
esp_err_t eh_host_wifi_set_ps(wifi_ps_type_t);
esp_err_t eh_host_wifi_get_ps(wifi_ps_type_t *);
"""
SEAM = r"""
#include "eh_host_wifi.h"
#include "rxdiag.h"
#include <assert.h>
#include <stdio.h>
extern int rx68_compare(const uint8_t *, uint32_t);
static const uint8_t endpoint[6];
static wifi_ps_type_t configured = WIFI_PS_MIN_MODEM;
static int step(char expected, int *mode) {
    char op;
    int rc;
    assert(scanf(" %c %d %d", &op, mode, &rc) == 3 && op == expected);
    return rc;
}
int eh_host_wifi_get_ps(wifi_ps_type_t *out) {
    int mode;
    int rc = step('G', &mode);
    if (!rc) *out = mode == -2 ? configured : (wifi_ps_type_t)mode;
    return rc;
}
int eh_host_wifi_set_ps(wifi_ps_type_t value) {
    int mode;
    int rc = step('S', &mode);
    assert(value == (wifi_ps_type_t)mode);
    configured = value; /* Simulate a change even when its reply is lost. */
    return rc;
}
void rx64_arm(const uint8_t p[6], uint32_t local) {
    int mode;
    assert(p == endpoint && local == 0 && step('A', &mode) == 0);
}
int rx64_c_echo(const uint8_t *p) {
    int mode;
    assert(p == endpoint);
    return step('P', &mode);
}
void rx64_note(unsigned stage, int a, int b) {
    int outcome;
    assert(stage == RX_RESULT && step('N', &outcome) == 0 && a == outcome && b == 0);
}
int rx68_exchange_snapshot(void) {
    int outcome;
    assert(step('X', &outcome) == 0);
    return outcome;
}
void rx64_dump(void) {
    int mode;
    assert(step('D', &mode) == 0);
}
void lab_event(const char *name, int64_t value) {
    printf("SG27 {\"event\":\"%s\",\"value\":%lld}\n", name,(long long)value);
}
int main(void) {
    int rc = rx68_compare(endpoint, 0);
    char extra;
    assert(scanf(" %c",&extra) == EOF);
    printf("%d\n",rc);
}
"""

class Comparison(unittest.TestCase):
    def test_control_sequences(self):
        import json
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            (folder/"eh_host_wifi.h").write_text(HEADER)
            (folder/"seam.c").write_text(SEAM)
            for target, enum in ((1,"WIFI_PS_MIN_MODEM"),(0,"WIFI_PS_NONE")):
                exe = folder/"control.exe"
                subprocess.run(["gcc","-std=c11","-Wall","-Wextra","-Werror","-I",str(folder),
                                "-I",str(HERE),"-DSG68_MODE="+enum,str(HERE/"ps_control.c"),
                                str(folder/"seam.c"),"-o",str(exe)],check=True)
                def trial(name, init=(1,0), set_rc=0, check=None, probe=0,
                          restore_set=0, restore_get=(1,0), expected=0, exchange=None, read_restored_state=False):
                    with self.subTest(target=target, case=name):
                        steps = []
                        wanted = [("requested",target)]
                        def get(label, result):
                            mode,rc = result
                            steps.append(("G",mode,rc))
                            wanted.append((label+"_rc",rc))
                            if rc == 0:
                                wanted.append((label+"_mode",mode))
                        get("initial",init)
                        if init == (1,0):
                            steps.append(("S",target,set_rc))
                            wanted.append(("set_rc",set_rc))
                            actual = (target,0) if check is None else check
                            if set_rc == 0:
                                get("check",actual)
                                if actual == (target,0):
                                    steps.extend([("A",0,0),("P",0,probe),("N",probe,0),("D",0,0)])
                                    saved = probe if exchange is None else exchange
                                    steps.append(("X",saved,0))
                                    wanted.extend([("exchange_rc",saved),("probe_rc",probe)])
                                    wanted.append(("retired",int(probe!=65)))
                            steps.append(("S",1,restore_set))
                            wanted.append(("restore_set_rc",restore_set))
                            steps.append(("G",-2 if read_restored_state else restore_get[0],restore_get[1]))
                            wanted.append(("restore_get_rc",restore_get[1]))
                            if restore_get[1]==0:
                                wanted.append(("restore_mode",restore_get[0]))
                            restored = restore_set==0 and restore_get==(1,0)
                            wanted.append(("restore",1 if restored else 2))
                        else:
                            wanted.append(("restore",0))
                        script = "".join(f"{op} {mode} {rc}\n" for op,mode,rc in steps)
                        result = subprocess.run([exe],input=script.encode(),capture_output=True,
                                                check=True,timeout=3).stdout.splitlines()
                        self.assertEqual(int(result.pop()),expected)
                        rows = [json.loads(receive(line)[5:]) for line in result]
                        self.assertEqual([(r["event"],r["value"]) for r in rows],
                                         [("rx68_"+k,v) for k,v in wanted])
                trial("verified exchange")
                trial("unknown initial",init=(1,-1),expected=75)
                trial("unexpected initial",init=(2,0),expected=75)
                trial("unexpected NONE baseline",init=(0,0),expected=75)
                trial("applied setter with lost response",set_rc=-1,expected=76,read_restored_state=True)
                trial("wrong readback",check=(1-target,0),expected=76)
                trial("unknown readback",check=(target,-1),expected=76)
                trial("echo failure",probe=72,expected=72)
                trial("unresolved retirement after echo",probe=65,expected=65,exchange=0)
                trial("unresolved worker without exchange outcome",probe=65,expected=65,exchange=-1)
                trial("restore setter failed despite original readback",restore_set=-1,expected=77)
                trial("restore mismatch",restore_get=(0,0),expected=77)
                trial("restore unavailable",restore_get=(1,-1),expected=77)
                trial("both setters uncertain",set_rc=-1,restore_set=-1,restore_get=(2,0),expected=77)
                trial("quarantine and recovery gap",probe=65,restore_get=(1,-1),expected=65,exchange=72)

if __name__=="__main__":
    unittest.main()
