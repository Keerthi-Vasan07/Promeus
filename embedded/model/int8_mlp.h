/* INT8 MLP (12-16-8-2) matching backend/edge/model.py exactly: int8 weights, int32 accumulators, per-layer requantisation. */
#ifndef PROMEUS_INT8_MLP_H
#define PROMEUS_INT8_MLP_H
#include "../dsp/dsp.h"
/* Returns 1 for anomaly, 0 for normal; *p_anomaly receives the anomaly probability. */
int promeus_model_predict(const real_t feat[PROMEUS_NFEAT], real_t *p_anomaly);
#endif
