#pragma once
/* #137: the calling task's name (sg_tor_arena.c sgtor_region_tor_task); a
 * test sets host_task_name. */
__attribute__((weak)) const char *host_task_name = "main";
static inline const char *pcTaskGetName(void *h) { (void)h; return host_task_name; }
/* #137: the calling task's stack start (sg_tor_arena.c on_tor_stack, xTaskGetStackStart); a test sets host_stack_start. */
__attribute__((weak)) unsigned char *host_stack_start = 0;
static inline void *xTaskGetStackStart(void *h) { (void)h; return host_stack_start; }
