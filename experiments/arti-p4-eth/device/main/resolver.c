#include <errno.h>
#include <netdb.h>
#include <stdatomic.h>
#include <string.h>

static atomic_uint denied;
/* #088: refused calls, for the D4 counters (netcount.c). */
unsigned resolver_denied(void) { return atomic_load(&denied); }
extern void lab_event(const char *, int64_t);
int __wrap_lwip_getaddrinfo(const char *node, const char *service, const struct addrinfo *hints, struct addrinfo **out)
{
    atomic_fetch_add(&denied, 1);
    if (out) *out = NULL;
    return EAI_FAIL;
}
int __wrap_getaddrinfo(const char *node, const char *service, const struct addrinfo *hints, struct addrinfo **out)
{
    return __wrap_lwip_getaddrinfo(node, service, hints, out);
}
struct hostent *__wrap_lwip_gethostbyname(const char *name)
{
    atomic_fetch_add(&denied, 1);
    h_errno = HOST_NOT_FOUND;
    return NULL;
}
struct hostent *__wrap_gethostbyname(const char *name) { return __wrap_lwip_gethostbyname(name); }
int __wrap_lwip_gethostbyname_r(const char *name, struct hostent *ent, char *buf, size_t buflen,
                               struct hostent **result, int *err)
{
    atomic_fetch_add(&denied, 1);
    if (result) *result = NULL;
    if (err) *err = HOST_NOT_FOUND;
    return ENOENT;
}
int __wrap_gethostbyname_r(const char *name, struct hostent *ent, char *buf, size_t buflen,
                          struct hostent **result, int *err)
{
    return __wrap_lwip_gethostbyname_r(name, ent, buf, buflen, result, err);
}
int __wrap_getnameinfo(const struct sockaddr *addr, socklen_t len, char *host, socklen_t hostlen,
                      char *service, socklen_t servicelen, int flags)
{
    atomic_fetch_add(&denied, 1);
    return EAI_FAIL;
}

int network_resolver_test(void)
{
    struct sockaddr_in addr = {.sin_family = AF_INET};
    struct addrinfo *result = NULL;
    char host[16];
    unsigned before = atomic_load(&denied);
    int forward = getaddrinfo("fixture.invalid", NULL, NULL, &result);
    int reverse = getnameinfo((struct sockaddr *)&addr, sizeof(addr), host, sizeof(host), NULL, 0, 0);
    unsigned count = atomic_load(&denied) - before;
    lab_event("resolver_rejected", count);
    return count == 2 && forward == EAI_FAIL && reverse == EAI_FAIL ? 0 : -1;
}
