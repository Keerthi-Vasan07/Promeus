#include "int8_mlp.h"
#include "model_params.h"
#include <math.h>

static int32_t clampi(double v, int lo, int hi) { return v < lo ? lo : (v > hi ? hi : (int32_t)v); }

int promeus_model_predict(const real_t feat[PROMEUS_NFEAT], real_t *p_anomaly) {
    int32_t q0[PM_IN], q1[PM_H1], q2[PM_H2];
    for (int i = 0; i < PM_IN; i++) {
        double xn = (feat[i] - PM_MEAN[i]) / PM_STD[i];
        xn = xn < -6 ? -6 : (xn > 6 ? 6 : xn);
        q0[i] = clampi(nearbyint(xn / PM_S_IN), -127, 127);          /* round-half-even, like numpy */
    }
    for (int j = 0; j < PM_H1; j++) {
        int32_t acc = PM_B1[j];
        for (int i = 0; i < PM_IN; i++) acc += q0[i] * (int32_t)PM_W1[i][j];
        q1[j] = clampi(nearbyint((acc > 0 ? acc : 0) * (PM_S_IN * PM_SW1 / PM_SACT1)), 0, 127);
    }
    for (int j = 0; j < PM_H2; j++) {
        int32_t acc = PM_B2[j];
        for (int i = 0; i < PM_H1; i++) acc += q1[i] * (int32_t)PM_W2[i][j];
        q2[j] = clampi(nearbyint((acc > 0 ? acc : 0) * (PM_SACT1 * PM_SW2 / PM_SACT2)), 0, 127);
    }
    double z[PM_OUT];
    for (int j = 0; j < PM_OUT; j++) {
        int32_t acc = PM_B3[j];
        for (int i = 0; i < PM_H2; i++) acc += q2[i] * (int32_t)PM_W3[i][j];
        z[j] = acc * (PM_SACT2 * PM_SW3);
    }
    double p = 1.0 / (1.0 + exp(z[0] - z[1]));                         /* softmax probability of class 1 */
    *p_anomaly = (real_t)p;
    return p >= 0.5;
}
