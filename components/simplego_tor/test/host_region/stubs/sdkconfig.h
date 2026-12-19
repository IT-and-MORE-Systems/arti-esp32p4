/* #131 host harness: the image's heap settings that matter here (desk r130a:
 * poisoning off, no task tracking, no hooks, heap code in IRAM). */
#pragma once
#define CONFIG_HEAP_POISONING_DISABLED 1
