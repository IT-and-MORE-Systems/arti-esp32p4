/* #080 (LAB ONLY): the ESP32-P4 has one process and no user database.
 * Arti's unix code paths ask for user and group identities (setuid check,
 * home directory lookup, file-permission policy). This platform answers
 * with one fixed, non-root identity and an empty user/group database, so
 * the setuid check sees uid == euid and gid == egid, home lookups find no
 * entry and no permission policy is relaxed by a fake match. */
#include <errno.h>
#include <stddef.h>

#define LAB_ID 1000

unsigned getuid(void) { return LAB_ID; }
unsigned geteuid(void) { return LAB_ID; }
unsigned getgid(void) { return LAB_ID; }
unsigned getegid(void) { return LAB_ID; }
int getgroups(int size, unsigned *list) { (void)size; (void)list; return 0; }

static int none(void **result) { if (result) *result = NULL; return 0; }
int getpwuid_r(unsigned uid, void *pwd, char *buf, size_t len, void **result) { (void)uid; (void)pwd; (void)buf; (void)len; return none(result); }
int getpwnam_r(const char *name, void *pwd, char *buf, size_t len, void **result) { (void)name; (void)pwd; (void)buf; (void)len; return none(result); }
int getgrgid_r(unsigned gid, void *grp, char *buf, size_t len, void **result) { (void)gid; (void)grp; (void)buf; (void)len; return none(result); }
int getgrnam_r(const char *name, void *grp, char *buf, size_t len, void **result) { (void)name; (void)grp; (void)buf; (void)len; return none(result); }
