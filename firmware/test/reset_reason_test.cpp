// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Googol Lee
//
// ResetReasonLogic 的主机端单元测试。运行:make fw-test(不需要 ESP-IDF)。

#include <cstdio>
#include <cstring>

#include "../main/include/ResetReasonLogic.h"

static int sFailures = 0;
static int sChecks   = 0;

#define CHECK_EQ(actual, expected)                                                                                         \
    do                                                                                                                     \
    {                                                                                                                      \
        ++sChecks;                                                                                                         \
        if ((actual) != (expected))                                                                                        \
        {                                                                                                                  \
            std::printf("FAIL %s:%d  %s != %s\n", __FILE__, __LINE__, #actual, #expected);                                 \
            ++sFailures;                                                                                                   \
        }                                                                                                                  \
    } while (0)

using K = BootReasonKind;

// 映射表见 ResetReasonLogic.h;这里逐项锁定,改映射必须同时改测试。
static void MapsEveryResetReason()
{
    CHECK_EQ(ClassifyResetReason(ESP_RST_UNKNOWN), K::kUnspecified);
    CHECK_EQ(ClassifyResetReason(ESP_RST_POWERON), K::kPowerOn);
    CHECK_EQ(ClassifyResetReason(ESP_RST_EXT), K::kPowerOn);
    CHECK_EQ(ClassifyResetReason(ESP_RST_SW), K::kSoftwareReset);
    CHECK_EQ(ClassifyResetReason(ESP_RST_PANIC), K::kSoftwareWatchdog);
    CHECK_EQ(ClassifyResetReason(ESP_RST_INT_WDT), K::kSoftwareWatchdog);
    CHECK_EQ(ClassifyResetReason(ESP_RST_TASK_WDT), K::kSoftwareWatchdog);
    CHECK_EQ(ClassifyResetReason(ESP_RST_WDT), K::kHardwareWatchdog);
    CHECK_EQ(ClassifyResetReason(ESP_RST_DEEPSLEEP), K::kUnspecified);
    CHECK_EQ(ClassifyResetReason(ESP_RST_BROWNOUT), K::kBrownOut);
    CHECK_EQ(ClassifyResetReason(ESP_RST_SDIO), K::kUnspecified);
    CHECK_EQ(ClassifyResetReason(ESP_RST_USB), K::kSoftwareReset);
    CHECK_EQ(ClassifyResetReason(ESP_RST_JTAG), K::kUnspecified);
    CHECK_EQ(ClassifyResetReason(ESP_RST_EFUSE), K::kUnspecified);
    CHECK_EQ(ClassifyResetReason(ESP_RST_PWR_GLITCH), K::kBrownOut);
    CHECK_EQ(ClassifyResetReason(ESP_RST_CPU_LOCKUP), K::kSoftwareWatchdog);
}

static void ValueOutsideTheEnumIsUnspecified()
{
    CHECK_EQ(ClassifyResetReason(static_cast<esp_reset_reason_t>(99)), K::kUnspecified);
}

static void EveryResetReasonHasAName()
{
    for (int i = ESP_RST_UNKNOWN; i <= ESP_RST_CPU_LOCKUP; ++i)
    {
        const char * name = ResetReasonName(static_cast<esp_reset_reason_t>(i));
        CHECK_EQ(std::strcmp(name, "?") != 0, true);
    }
    CHECK_EQ(std::strcmp(ResetReasonName(ESP_RST_PANIC), "PANIC"), 0);
    CHECK_EQ(std::strcmp(ResetReasonName(static_cast<esp_reset_reason_t>(99)), "?"), 0);
}

int main()
{
    MapsEveryResetReason();
    ValueOutsideTheEnumIsUnspecified();
    EveryResetReasonHasAName();
    if (sFailures != 0)
    {
        std::printf("reset_reason_test: %d of %d checks failed\n", sFailures, sChecks);
        return 1;
    }
    std::printf("reset_reason_test: %d checks passed\n", sChecks);
    return 0;
}
