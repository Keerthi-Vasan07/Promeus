/* PROMEUS firmware application loop (platform independent).
 *
 * STATUS: reference implementation written for ESP32 / STM32 integration. The DSP + model code it calls IS compiled and
 * numerically verified on a host compiler (embedded/tests/run_parity.py). This file itself has NOT been compiled for or
 * run on any microcontroller, and no latency / power / memory figure has been measured on hardware.
 *
 * Data flow:  ADC timer ISR -> ring buffer -> [128 samples ready] -> preprocess -> features -> INT8 model -> UART/WiFi frame
 */
#include <stdio.h>
#include <stdint.h>
#include "../dsp/dsp.h"
#include "../model/int8_mlp.h"
#include "../communication/frame.h"
#include "hal.h"

static volatile real_t g_ring[PROMEUS_WINDOW];
static volatile uint32_t g_count;

/* Called by the 1 kHz sampling timer interrupt. */
void promeus_on_sample_tick(void) {
    if (g_count < PROMEUS_WINDOW) g_ring[g_count++] = (real_t)hal_adc_read_accel_g();
}

int main(void) {
    hal_init();                                    /* clocks, ADC, tach input, temperature/current sensors, UART or WiFi */
    hal_start_sampling_timer_1khz();
    real_t raw[PROMEUS_WINDOW], x[PROMEUS_WINDOW], feat[PROMEUS_NFEAT];
    for (;;) {
        if (g_count < PROMEUS_WINDOW) { hal_sleep_until_interrupt(); continue; }
        for (int i = 0; i < PROMEUS_WINDOW; i++) raw[i] = g_ring[i];
        g_count = 0;                               /* start collecting the next window immediately */
        uint32_t t0 = hal_cycle_counter();
        promeus_preprocess(raw, x);
        real_t temp = (real_t)hal_read_temperature_c(), cur = (real_t)hal_read_current_a();
        promeus_features(x, temp, cur, feat);
        real_t p;
        int anomaly = promeus_model_predict(feat, &p);
        uint32_t cycles = hal_cycle_counter() - t0;  /* convert with the real core clock to MEASURE latency on hardware */
        promeus_frame_t f = { raw, (real_t)hal_read_rpm(), (real_t)hal_read_rpm_trend(), cur, temp, (real_t)hal_read_load_pct(), anomaly, p, cycles };
        promeus_send_frame_json(&f);               /* JSON line over UART, or HTTP POST /api/sensors/telemetry over WiFi */
    }
}
