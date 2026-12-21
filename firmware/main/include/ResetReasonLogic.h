/*
 *
 *    Copyright (c) 2026 Googol Lee
 *    All rights reserved.
 *
 *    Licensed under the Apache License, Version 2.0 (the "License");
 *    you may not use this file except in compliance with the License.
 *    You may obtain a copy of the License at
 *
 *        http://www.apache.org/licenses/LICENSE-2.0
 *
 *    Unless required by applicable law or agreed to in writing, software
 *    distributed under the License is distributed on an "AS IS" BASIS,
 *    WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 *    See the License for the specific language governing permissions and
 *    limitations under the License.
 */

/**
 * @file ResetReasonLogic.h
 *
 * Maps the ESP-IDF reset reason to the categories of the Matter General Diagnostics BootReason,
 * with no Matter dependency so it can be unit-tested on the host (see firmware/test, `make fw-test`;
 * the host build uses firmware/test/mock/esp_system.h). BootReason.cpp converts the result to the
 * Matter enum.
 *
 * Matter has no "crash" value, so a panic is reported as a software watchdog reset, and the
 * reset-by-pin and reset-by-USB cases are reported as power-on and software reset.
 *
 **/

#pragma once

#include "esp_system.h"

enum class BootReasonKind
{
    kUnspecified,
    kPowerOn,
    kBrownOut,
    kSoftwareReset,
    kSoftwareWatchdog,
    kHardwareWatchdog,
};

inline BootReasonKind ClassifyResetReason(esp_reset_reason_t reason)
{
    switch (reason)
    {
    case ESP_RST_POWERON:
    case ESP_RST_EXT:
        return BootReasonKind::kPowerOn;
    case ESP_RST_BROWNOUT:
    case ESP_RST_PWR_GLITCH:
        return BootReasonKind::kBrownOut;
    case ESP_RST_SW:
    case ESP_RST_USB:
        return BootReasonKind::kSoftwareReset;
    case ESP_RST_PANIC:
    case ESP_RST_INT_WDT:
    case ESP_RST_TASK_WDT:
    case ESP_RST_CPU_LOCKUP:
        return BootReasonKind::kSoftwareWatchdog;
    case ESP_RST_WDT:
        return BootReasonKind::kHardwareWatchdog;
    default:
        return BootReasonKind::kUnspecified;
    }
}

inline const char * ResetReasonName(esp_reset_reason_t reason)
{
    switch (reason)
    {
    case ESP_RST_UNKNOWN:
        return "UNKNOWN";
    case ESP_RST_POWERON:
        return "POWERON";
    case ESP_RST_EXT:
        return "EXT";
    case ESP_RST_SW:
        return "SW";
    case ESP_RST_PANIC:
        return "PANIC";
    case ESP_RST_INT_WDT:
        return "INT_WDT";
    case ESP_RST_TASK_WDT:
        return "TASK_WDT";
    case ESP_RST_WDT:
        return "WDT";
    case ESP_RST_DEEPSLEEP:
        return "DEEPSLEEP";
    case ESP_RST_BROWNOUT:
        return "BROWNOUT";
    case ESP_RST_SDIO:
        return "SDIO";
    case ESP_RST_USB:
        return "USB";
    case ESP_RST_JTAG:
        return "JTAG";
    case ESP_RST_EFUSE:
        return "EFUSE";
    case ESP_RST_PWR_GLITCH:
        return "PWR_GLITCH";
    case ESP_RST_CPU_LOCKUP:
        return "CPU_LOCKUP";
    default:
        return "?";
    }
}
