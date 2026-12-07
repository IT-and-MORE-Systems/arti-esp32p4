/* Run after association. A timed-out setter can still have changed the C6. */
#include "eh_host_wifi.h"
#include "rxdiag.h"

extern void lab_event(const char *, int64_t);
extern int rx64_c_echo(const uint8_t *);
extern int rx68_exchange_snapshot(void);

_Static_assert(SG68_MODE == WIFI_PS_MIN_MODEM || SG68_MODE == WIFI_PS_NONE,
               "unsupported measurement condition");

/* Keep the selected enum independently identifiable in the linked image. */
__attribute__((noipa)) wifi_ps_type_t rx68_condition(void)
{
    return SG68_MODE;
}

int rx68_compare(const uint8_t *endpoint, uint32_t local_ip)
{
    wifi_ps_type_t requested = rx68_condition();
    wifi_ps_type_t original, actual;
    lab_event("rx68_requested", requested);
    esp_err_t rc = eh_host_wifi_get_ps(&original);
    lab_event("rx68_initial_rc", rc);
    if (rc == ESP_OK)
        lab_event("rx68_initial_mode", original);
    if (rc != ESP_OK || original != WIFI_PS_MIN_MODEM) {
        lab_event("rx68_restore", 0); /* No setter issued. */
        return 75;
    }

    int outcome = 76;
    rc = eh_host_wifi_set_ps(requested);
    lab_event("rx68_set_rc", rc);
    if (rc == ESP_OK) {
        rc = eh_host_wifi_get_ps(&actual);
        lab_event("rx68_check_rc", rc);
        if (rc == ESP_OK)
            lab_event("rx68_check_mode", actual);
        if (rc == ESP_OK && actual == requested) {
            rx64_arm(endpoint, local_ip);
            outcome = rx64_c_echo(endpoint);
            rx64_note(RX_RESULT, outcome, 0);
            rx64_dump();
            lab_event("rx68_exchange_rc", rx68_exchange_snapshot());
            lab_event("rx68_probe_rc", outcome);
            lab_event("rx68_retired", outcome != 65);
        }
    }

    /* Read back even after a failed restore setter. Preserve both outcomes. */
    esp_err_t restore_rc = eh_host_wifi_set_ps(original);
    lab_event("rx68_restore_set_rc", restore_rc);
    rc = eh_host_wifi_get_ps(&actual);
    lab_event("rx68_restore_get_rc", rc);
    if (rc == ESP_OK)
        lab_event("rx68_restore_mode", actual);
    bool restored = restore_rc == ESP_OK && rc == ESP_OK && actual == original;
    lab_event("rx68_restore", restored ? 1 : 2);
    if (outcome == 65)
        return 65; /* The worker may still own the descriptor. */
    return restored ? outcome : 77;
}
