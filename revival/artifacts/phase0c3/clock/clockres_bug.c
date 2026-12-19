#define _GNU_SOURCE
#include <time.h>
#include <dlfcn.h>
#include <stddef.h>

/* Simulate the SonicPad 4.9.191 clock_getres defect observed read-only on the
 * device: dynamic clocks return success with invalid/uninitialized-looking
 * data while CPU clocks work.  The real device returned huge tv_nsec values;
 * 1 second is used here to exercise the Python/asyncio resolution path while
 * staying within CPython's resolution <= 1.0 invariant. */
static int (*real_clock_getres)(clockid_t, struct timespec *);

int clock_getres(clockid_t clk_id, struct timespec *res)
{
    if (clk_id == CLOCK_REALTIME || clk_id == CLOCK_MONOTONIC ||
        clk_id == CLOCK_MONOTONIC_RAW) {
        if (res != NULL) {
            res->tv_sec = 1;
            res->tv_nsec = 0;
        }
        return 0;
    }
    if (real_clock_getres == NULL) {
        real_clock_getres = dlsym(RTLD_NEXT, "clock_getres");
    }
    if (real_clock_getres == NULL) {
        return -1;
    }
    return real_clock_getres(clk_id, res);
}
