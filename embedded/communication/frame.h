/* Telemetry frame: one JSON object per line. Field names match POST /api/sensors/telemetry exactly (see PROTOCOL.md). */
#ifndef PROMEUS_FRAME_H
#define PROMEUS_FRAME_H
#include <stdint.h>
#include "../dsp/dsp.h"
typedef struct {
    const real_t *samples; real_t rpm, rpm_trend, current_a, temperature_c, load_pct;
    int device_anomaly; real_t device_score; uint32_t cycles;
} promeus_frame_t;
void promeus_send_frame_json(const promeus_frame_t *f);
#endif
