#include "model_api.h"
#include "edge-impulse-sdk/classifier/ei_run_classifier.h"
#include <cstring>

static const float *s_features = nullptr;
static size_t s_features_len = 0;

static int get_signal_data(size_t offset, size_t length, float *out_ptr) {
    if (offset + length > s_features_len) {
        return -1;
    }
    memcpy(out_ptr, s_features + offset, length * sizeof(float));
    return 0;
}

extern "C" model_result_t model_classify(const float *features, int features_len) {
    model_result_t result;
    result.confidence = 0.0f;
    result.inference_time_ms = 0;
    result.label_index = -1;

    if (!features || features_len != EI_CLASSIFIER_DSP_INPUT_FRAME_SIZE) {
        return result;
    }

    s_features = features;
    s_features_len = (size_t)features_len;

    signal_t signal;
    signal.total_length = EI_CLASSIFIER_DSP_INPUT_FRAME_SIZE;
    signal.get_data = &get_signal_data;

    ei_impulse_result_t ei_result = { 0 };
    EI_IMPULSE_ERROR r = run_classifier(&signal, &ei_result, false);
    if (r != EI_IMPULSE_OK) {
        return result;
    }

    result.inference_time_ms = ei_result.timing.dsp + ei_result.timing.classification;

    float best_val = -1.0f;
    int best_idx = -1;

    for (size_t ix = 0; ix < EI_CLASSIFIER_LABEL_COUNT; ix++) {
        if (ei_result.classification[ix].value > best_val) {
            best_val = ei_result.classification[ix].value;
            best_idx = (int)ix;
        }
    }

    result.confidence = best_val * 100.0f; // dalam persen (0 - 100%)
    result.label_index = best_idx;

    return result;
}