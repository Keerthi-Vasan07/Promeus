/* Hardware abstraction layer: implement once per board (see platformio.ini for ESP32 and STM32 targets). */
#ifndef PROMEUS_HAL_H
#define PROMEUS_HAL_H
#include <stdint.h>
void hal_init(void);
void hal_start_sampling_timer_1khz(void);          /* must call promeus_on_sample_tick() at exactly 1 kHz */
void hal_sleep_until_interrupt(void);
float hal_adc_read_accel_g(void);                  /* accelerometer in g */
float hal_read_temperature_c(void);
float hal_read_current_a(void);
float hal_read_rpm(void);
float hal_read_rpm_trend(void);                    /* rpm per second, e.g. from successive tach readings */
float hal_read_load_pct(void);
uint32_t hal_cycle_counter(void);                  /* DWT->CYCCNT on Cortex-M, esp_cpu_get_cycle_count() on ESP32 */
void hal_uart_write(const char *s);
void promeus_on_sample_tick(void);
#endif
