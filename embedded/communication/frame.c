#include "frame.h"
#include "../firmware/hal.h"
#include <stdio.h>

void promeus_send_frame_json(const promeus_frame_t *f) {
    char buf[96];
    hal_uart_write("{\"source\":\"mcu\",\"is_simulated\":false,\"samples\":[");
    for (int i = 0; i < PROMEUS_WINDOW; i++) { snprintf(buf, sizeof buf, "%s%.5f", i ? "," : "", (double)f->samples[i]); hal_uart_write(buf); }
    snprintf(buf, sizeof buf, "],\"rpm\":%.1f,\"rpm_trend\":%.1f,", (double)f->rpm, (double)f->rpm_trend); hal_uart_write(buf);
    snprintf(buf, sizeof buf, "\"current_a\":%.3f,\"temperature_c\":%.2f,", (double)f->current_a, (double)f->temperature_c); hal_uart_write(buf);
    snprintf(buf, sizeof buf, "\"load_pct\":%.1f,\"device_label\":\"%s\",", (double)f->load_pct, f->device_anomaly ? "anomaly" : "normal"); hal_uart_write(buf);
    snprintf(buf, sizeof buf, "\"device_score\":%.4f,\"cycles\":%lu}\n", (double)f->device_score, (unsigned long)f->cycles); hal_uart_write(buf);
}
