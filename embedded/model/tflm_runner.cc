// TensorFlow Lite Micro deployment path (alternative to the plain-C int8_mlp.c reference).
// STATUS: template, not compiled here. Produce model_data.h with:
//   python -m ml.quantization.export_tflite   (needs TensorFlow)  then  xxd -i edge_model_int8.tflite > model_data.h
#include <cstdint>
#include "tensorflow/lite/micro/micro_interpreter.h"
#include "tensorflow/lite/micro/micro_mutable_op_resolver.h"
#include "tensorflow/lite/schema/schema_generated.h"
#include "model_data.h"

namespace {
constexpr int kArenaSize = 20 * 1024;        // target: < 50 KB SRAM (measure with interpreter.arena_used_bytes() on device)
alignas(16) uint8_t g_arena[kArenaSize];
tflite::MicroMutableOpResolver<3> g_resolver;
tflite::MicroInterpreter *g_interp = nullptr;
}  // namespace

extern "C" int promeus_tflm_init() {
    g_resolver.AddFullyConnected(); g_resolver.AddSoftmax(); g_resolver.AddQuantize();
    static tflite::MicroInterpreter interp(tflite::GetModel(g_model_data), g_resolver, g_arena, kArenaSize);
    g_interp = &interp;
    return g_interp->AllocateTensors() == kTfLiteOk ? 0 : -1;
}

// `features` are the 12 standardised floats; returns 1 for anomaly.
extern "C" int promeus_tflm_predict(const float *features, float *p_anomaly) {
    TfLiteTensor *in = g_interp->input(0);
    for (int i = 0; i < 12; i++) in->data.int8[i] = static_cast<int8_t>(features[i] / in->params.scale + in->params.zero_point);
    if (g_interp->Invoke() != kTfLiteOk) return -1;
    TfLiteTensor *out = g_interp->output(0);
    *p_anomaly = (out->data.int8[1] - out->params.zero_point) * out->params.scale;
    return *p_anomaly >= 0.5f;
}
