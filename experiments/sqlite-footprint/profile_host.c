/* Run against the sqlite3.lib from the Windows constructor test build. */
#include "sqlite3.h"
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define CHECK(expr) do { if (!(expr)) { fprintf(stderr, "failed: %s\n", #expr); return 1; } } while (0)

int main(void)
{
    static uint64_t arena[1572864 / sizeof(uint64_t)];
    const char *removed[] = {
        "ENABLE_FTS3", "ENABLE_FTS3_PARENTHESIS", "ENABLE_FTS4", "ENABLE_FTS5", "ENABLE_RTREE"
    };
    for (size_t i = 0; i < sizeof(removed) / sizeof(*removed); ++i) {
        CHECK(!sqlite3_compileoption_used(removed[i]));
    }
    CHECK(sqlite3_compileoption_used("ENABLE_MEMSYS5"));
    CHECK(sqlite3_compileoption_used("OMIT_LOAD_EXTENSION"));
    CHECK(sqlite3_compileoption_used("OMIT_WAL"));
    CHECK(sqlite3_compileoption_used("MAX_MMAP_SIZE=0"));
    CHECK(sqlite3_config(SQLITE_CONFIG_HEAP, arena, (int)sizeof(arena), 64) == SQLITE_OK);
    CHECK(sqlite3_initialize() == SQLITE_OK);
    sqlite3_vfs *vfs = sqlite3_vfs_find(NULL);
    CHECK(vfs && !vfs->pNext && strcmp(vfs->zName, "lab-memory-only") == 0);
    CHECK(sqlite3_malloc(sizeof(arena) + 1) == NULL);
    void *p = sqlite3_malloc(2048);
    uintptr_t base = (uintptr_t)arena;
    CHECK((uintptr_t)p >= base && (uintptr_t)p - base <= sizeof(arena) - 2048);
    sqlite3_free(p);
    CHECK(sqlite3_shutdown() == SQLITE_OK);
    puts("PASS candidate compile options, private VFS, arena exhaustion and recovery");
    return 0;
}
