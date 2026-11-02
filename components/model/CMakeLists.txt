cmake_minimum_required(VERSION 3.16)

# Collect source files
file(GLOB_RECURSE MODEL_SRCS
    "model_api.cpp"
    "tflite-model/*.cpp"
)

# Collect Edge Impulse SDK sources (excluding CMSIS and other non-espressif ports)
file(GLOB_RECURSE SDK_SRCS
    "edge-impulse-sdk/classifier/*.cpp"
    "edge-impulse-sdk/dsp/*.cpp"
    "edge-impulse-sdk/tensorflow/*.cc"
    "edge-impulse-sdk/tensorflow/*.cpp"
    "edge-impulse-sdk/third_party/*.cc"
    "edge-impulse-sdk/third_party/*.cpp"
    "edge-impulse-sdk/third_party/*.c"
    "edge-impulse-sdk/porting/espressif/*.cpp"
    "edge-impulse-sdk/porting/espressif/*.c"
)

set(COMPONENT_SRCS ${MODEL_SRCS} ${SDK_SRCS})

idf_component_register(
    SRCS ${COMPONENT_SRCS}
    INCLUDE_DIRS
        "include"
        "."
        "model-parameters"
        "tflite-model"
        "edge-impulse-sdk"
        "edge-impulse-sdk/classifier"
        "edge-impulse-sdk/porting"
        "edge-impulse-sdk/porting/espressif"
        "edge-impulse-sdk/porting/espressif/esp-dsp/modules/common/include"
        "edge-impulse-sdk/porting/espressif/esp-dsp/modules/fft/include"
        "edge-impulse-sdk/porting/espressif/ESP-NN"
        "edge-impulse-sdk/porting/espressif/ESP-NN/include"
    REQUIRES
        esp_timer
        freertos
        nvs_flash
)

target_compile_options(${COMPONENT_LIB} PRIVATE
    -fno-exceptions
    -fno-rtti
    -std=gnu++17
)

target_compile_definitions(${COMPONENT_LIB} PRIVATE
    EI_PORTING_ESPRESSIF=1
)