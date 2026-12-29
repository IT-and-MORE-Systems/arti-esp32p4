/* #179 NVS host test: from tests/host of IT-and-MORE-Systems/simplego-phone, main f2495d9c. */
#pragma once
typedef int _lock_t;
#define _lock_acquire(l) ((void)(l))
#define _lock_release(l) ((void)(l))
#define _lock_close(l) ((void)(l))
