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

#include "BootReason.h"
#include "ResetReasonLogic.h"

#include "esp_log.h"

#include <platform/DiagnosticDataProvider.h>
#include <platform/ESP32/DiagnosticDataProviderImpl.h>

using namespace ::chip::DeviceLayer;

namespace {

const char TAG[] = "boot-reason";

// The platform implementation only maps a few reset reasons and leaves the rest (a panic, the task
// watchdog, ...) as Unspecified. Ask it first, so that its "software update completed" detection
// stays, and fill in only what it left unspecified.
class AppDiagnosticDataProvider : public DiagnosticDataProviderImpl
{
public:
    CHIP_ERROR GetBootReason(BootReasonType & bootReason) override
    {
        CHIP_ERROR err = DiagnosticDataProviderImpl::GetBootReason(bootReason);
        if (err != CHIP_NO_ERROR || bootReason != BootReasonType::kUnspecified)
        {
            return err;
        }
        switch (ClassifyResetReason(esp_reset_reason()))
        {
        case BootReasonKind::kPowerOn:
            bootReason = BootReasonType::kPowerOnReboot;
            break;
        case BootReasonKind::kBrownOut:
            bootReason = BootReasonType::kBrownOutReset;
            break;
        case BootReasonKind::kSoftwareReset:
            bootReason = BootReasonType::kSoftwareReset;
            break;
        case BootReasonKind::kSoftwareWatchdog:
            bootReason = BootReasonType::kSoftwareWatchdogReset;
            break;
        case BootReasonKind::kHardwareWatchdog:
            bootReason = BootReasonType::kHardwareWatchdogReset;
            break;
        case BootReasonKind::kUnspecified:
            break;
        }
        return CHIP_NO_ERROR;
    }
};

AppDiagnosticDataProvider sDiagnosticDataProvider;

} // namespace

void InitBootReason()
{
    esp_reset_reason_t reason = esp_reset_reason();
    ESP_LOGI(TAG, "Last reset reason: %s (%d)", ResetReasonName(reason), static_cast<int>(reason));
    SetDiagnosticDataProvider(&sDiagnosticDataProvider);
}
