/* GENERATED: 2nd-order Butterworth band-pass 3-400 Hz @ 1 kHz as 2 biquad sections (scipy sos), plus steady-state init. */
#ifndef PROMEUS_FILTER_COEFFS_H
#define PROMEUS_FILTER_COEFFS_H
#define PF_SECTIONS 2
/* each row: b0 b1 b2 a1 a2 (a0 = 1), direct-form II transposed (CMSIS-DSP arm_biquad_cascade_df2T layout uses -a1,-a2) */
static const double PF_SOS[2][5] = { 0.6302144041328479, 1.2604288082656958, 0.6302144041328479, 1.1416952727719698, 0.4130597572397635, 1.0, -2.0, 1.0, -1.973343097810542, 0.9736958673309489 };
static const double PF_ZI[2][2] = { 0.35651723428957005, 0.22263527310528974, -0.9867316384224182, 0.9867316384224182 };
#endif
