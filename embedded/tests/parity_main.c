/* Reads "s0 ... s127 temperature current" per line on stdin; prints 12 features, probability and label. */
#include <stdio.h>
#include "../dsp/dsp.h"
#include "../model/int8_mlp.h"

int main(void) {
    real_t raw[PROMEUS_WINDOW], x[PROMEUS_WINDOW], f[PROMEUS_NFEAT];
    for (;;) {
        double v, temp, cur;
        for (int i = 0; i < PROMEUS_WINDOW; i++) { if (scanf("%lf", &v) != 1) return 0; raw[i] = (real_t)v; }
        if (scanf("%lf %lf", &temp, &cur) != 2) return 1;
        promeus_preprocess(raw, x);
        promeus_features(x, (real_t)temp, (real_t)cur, f);
        real_t p; int label = promeus_model_predict(f, &p);
        for (int i = 0; i < PROMEUS_NFEAT; i++) printf("%.9g ", (double)f[i]);
        printf("%.9g %d\n", (double)p, label);
    }
}
