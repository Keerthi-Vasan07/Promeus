/* PROMEUS edge DSP: preprocessing + feature extraction for a 128-sample window.
 * Portable C99. Host/reference build uses double; define PROMEUS_USE_FLOAT for MCU builds (FPU).
 * On Cortex-M the naive DFT below can be replaced by CMSIS-DSP arm_rfft_fast_f32 and the biquad loop by
 * arm_biquad_cascade_df2T_f32 (same coefficients, see filter_coeffs.h). */
#ifndef PROMEUS_DSP_H
#define PROMEUS_DSP_H

#ifdef PROMEUS_USE_FLOAT
typedef float real_t;
#else
typedef double real_t;
#endif

#define PROMEUS_WINDOW 128
#define PROMEUS_NFEAT 12
#define PROMEUS_FS_HZ 1000.0
#define PROMEUS_RATED_CURRENT_A 10.0

/* DC/linear detrend + causal band-pass (3-400 Hz). `in` and `out` hold PROMEUS_WINDOW samples. */
void promeus_preprocess(const real_t *in, real_t *out);

/* Feature order: rms peak crest kurtosis skewness dominant_freq spectral_centroid low_band high_band zcr temp_norm current_ratio */
void promeus_features(const real_t *x, real_t temperature_c, real_t current_a, real_t *feat);

#endif
