#include "dsp.h"
#include "filter_coeffs.h"
#include <math.h>

void promeus_preprocess(const real_t *in, real_t *out) {
    const int n = PROMEUS_WINDOW;
    real_t x[PROMEUS_WINDOW];
    double tm = (n - 1) / 2.0, ym = 0, sxy = 0, sxx = 0;
    for (int i = 0; i < n; i++) ym += in[i];
    ym /= n;
    for (int i = 0; i < n; i++) { sxy += (i - tm) * (in[i] - ym); sxx += (i - tm) * (i - tm); }
    double b = sxy / sxx, a = ym - b * tm;                       /* least-squares line (scipy detrend 'linear') */
    for (int i = 0; i < n; i++) x[i] = (real_t)(in[i] - (a + b * i));
    real_t z[PF_SECTIONS][2];
    for (int s = 0; s < PF_SECTIONS; s++) { z[s][0] = (real_t)(PF_ZI[s][0] * x[0]); z[s][1] = (real_t)(PF_ZI[s][1] * x[0]); }
    for (int i = 0; i < n; i++) {                                 /* cascade of biquads, direct form II transposed */
        real_t v = x[i];
        for (int s = 0; s < PF_SECTIONS; s++) {
            real_t y = (real_t)(PF_SOS[s][0] * v + z[s][0]);
            z[s][0] = (real_t)(PF_SOS[s][1] * v - PF_SOS[s][3] * y + z[s][1]);
            z[s][1] = (real_t)(PF_SOS[s][2] * v - PF_SOS[s][4] * y);
            v = y;
        }
        out[i] = v;
    }
}

static int sgn(real_t v) { return (v > 0) - (v < 0); }

void promeus_features(const real_t *x, real_t temperature_c, real_t current_a, real_t *f) {
    const int n = PROMEUS_WINDOW;
    double mean = 0, ss = 0, peak = 0;
    for (int i = 0; i < n; i++) { mean += x[i]; ss += (double)x[i] * x[i]; if (fabs(x[i]) > peak) peak = fabs(x[i]); }
    mean /= n;
    double rms = sqrt(ss / n) + 1e-12, var = 0, m3 = 0, m4 = 0;
    for (int i = 0; i < n; i++) { double c = x[i] - mean; var += c * c; m3 += c * c * c; m4 += c * c * c * c; }
    var /= n; m3 /= n; m4 /= n;
    double v = var + 1e-12;
    f[0] = (real_t)rms; f[1] = (real_t)peak; f[2] = (real_t)(peak / rms);
    f[3] = (real_t)(m4 / (v * v)); f[4] = (real_t)(m3 / pow(v, 1.5));
    /* Hann-windowed magnitude spectrum (bins 0..N/2) */
    double spec[PROMEUS_WINDOW / 2 + 1], power_total = 0, low = 0, high = 0, wsum = 0, fsum = 0, best = -1;
    int best_k = 1;
    for (int k = 0; k <= n / 2; k++) {
        double re = 0, im = 0;
        for (int t = 0; t < n; t++) {
            double w = 0.5 - 0.5 * cos(2.0 * M_PI * t / (n - 1));
            double ang = 2.0 * M_PI * k * t / n;
            re += x[t] * w * cos(ang); im -= x[t] * w * sin(ang);
        }
        spec[k] = sqrt(re * re + im * im);
    }
    for (int k = 1; k <= n / 2; k++) {
        double freq = k * PROMEUS_FS_HZ / n, p = spec[k] * spec[k];
        power_total += p; wsum += spec[k]; fsum += freq * spec[k];
        if (freq >= 3 && freq < 60) low += p;
        if (freq >= 150) high += p;
        if (spec[k] > best) { best = spec[k]; best_k = k; }
    }
    power_total += 1e-12;
    f[5] = (real_t)(best_k * PROMEUS_FS_HZ / n);
    f[6] = (real_t)(fsum / (wsum + 1e-12));
    f[7] = (real_t)(low / power_total); f[8] = (real_t)(high / power_total);
    double zc = 0;
    for (int i = 0; i + 1 < n; i++) zc += abs(sgn(x[i + 1]) - sgn(x[i]));
    f[9] = (real_t)(zc / (n - 1) / 2.0);
    f[10] = (real_t)(temperature_c / 100.0);
    f[11] = (real_t)(current_a / PROMEUS_RATED_CURRENT_A);
}
