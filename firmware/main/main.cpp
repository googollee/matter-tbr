/*
 *
 *    Copyright (c) 2022 Project CHIP Authors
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
 *
 *    Modified by Googol Lee (2026): added the BOOT button handler (Button.h) the e-paper status display (Display.h) and the border router REST server.
 */

#include "BootReason.h"
#include "BorderRouterDelegate.h"
#include "Button.h"
#include "DebugShell.h"
#include "Display.h"
#include "DeviceCallbacks.h"

#include <common/CHIPDeviceManager.h>
#include <common/Esp32AppServer.h>
#include <common/Esp32ThreadInit.h>
#include <shell_extension/openthread_cli_register.h>

#include "core/CHIPPersistentStorageDelegate.h"
#include "esp_br_web.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_openthread_border_router.h"
#include "esp_spiffs.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "mdns.h"
#include "nvs_flash.h"
#include "shell_extension/launch.h"
#include "support/CHIPMem.h"

#include <app/clusters/thread-border-router-management-server/thread-border-router-management-server.h>
#include <app/server/Server.h>
#include <credentials/DeviceAttestationCredsProvider.h>
#include <credentials/examples/DeviceAttestationCredsExample.h>
#include <platform/ESP32/ESP32Utils.h>
#include <setup_payload/OnboardingCodesUtil.h>

#if CONFIG_ENABLE_ESP32_FACTORY_DATA_PROVIDER
#include <platform/ESP32/ESP32FactoryDataProvider.h>
#endif // CONFIG_ENABLE_ESP32_FACTORY_DATA_PROVIDER

#if CONFIG_ENABLE_ESP32_DEVICE_INFO_PROVIDER
#include <platform/ESP32/ESP32DeviceInfoProvider.h>
#else
#include <DeviceInfoProviderImpl.h>
#endif // CONFIG_ENABLE_ESP32_DEVICE_INFO_PROVIDER

using namespace ::chip;
using namespace ::chip::Credentials;
using namespace ::chip::DeviceManager;
using namespace ::chip::DeviceLayer;
using namespace ::chip::app::Clusters;

namespace {
#if CONFIG_ENABLE_ESP32_FACTORY_DATA_PROVIDER
DeviceLayer::ESP32FactoryDataProvider sFactoryDataProvider;
#endif // CONFIG_ENABLE_ESP32_FACTORY_DATA_PROVIDER

#if CONFIG_ENABLE_ESP32_DEVICE_INFO_PROVIDER
DeviceLayer::ESP32DeviceInfoProvider gExampleDeviceInfoProvider;
#else
DeviceLayer::DeviceInfoProviderImpl gExampleDeviceInfoProvider;
#endif // CONFIG_ENABLE_ESP32_DEVICE_INFO_PROVIDER
} // namespace

static const char TAG[] = "thread-br-app";

static AppDeviceCallbacks EchoCallbacks;
static AppDeviceCallbacksDelegate sAppDeviceCallbacksDelegate;

static constexpr EndpointId kThreadBRMgmtEndpoint = 1;
static BorderRouterDelegate * sThreadBRDelegate;
static ThreadBorderRouterManagement::ServerInstance * sThreadBRMgmtInstance;

// REST API 和网页界面,HA 的 OpenThread Border Router 集成经它管理 Thread 网络。
// 服务在拿到 IP 后由组件自己启动,所以要在 Wi-Fi 连接之前调用。
static esp_err_t StartBorderRouterWeb()
{
    esp_vfs_spiffs_conf_t conf = {};
    conf.base_path             = "/spiffs";
    conf.partition_label       = "web_storage";
    conf.max_files             = 10;
    esp_err_t err              = esp_vfs_spiffs_register(&conf);
    if (err != ESP_OK)
    {
        return err;
    }
    // 组件要向 mDNS 注册回调;Matter 之后再调 mdns_init() 是无操作
    err = mdns_init();
    if (err != ESP_OK)
    {
        return err;
    }
    static char sBasePath[] = "/spiffs";
    esp_br_web_start(sBasePath);
    return ESP_OK;
}

static void InitServer(intptr_t context)
{
    // Print QR Code URL
    PrintOnboardingCodes(chip::RendezvousInformationFlags(CONFIG_RENDEZVOUS_MODE));

    Esp32AppServer::Init(); // Init ZCL Data Model and CHIP App Server AND Initialize device attestation config
    PersistentStorageDelegate * storageDelegate = &chip::Server::GetInstance().GetPersistentStorage();
    sThreadBRDelegate = chip::Platform::New<BorderRouterDelegate>(storageDelegate);
    sThreadBRMgmtInstance = chip::Platform::New<ThreadBorderRouterManagement::ServerInstance>(
        kThreadBRMgmtEndpoint, sThreadBRDelegate, chip::Server::GetInstance().GetFailSafeContext());
    char borderRouterName[] = "Espressif-ThreadBR";
    sThreadBRDelegate->SetThreadBorderRouterName(CharSpan(borderRouterName));
    CHIP_ERROR err = sThreadBRMgmtInstance->Init();
    if (err != CHIP_NO_ERROR)
    {
        // go on: the rest of Matter and the REST API do not depend on this cluster
        ESP_LOGE(TAG, "Failed to initialize the Thread BR management cluster: %" CHIP_ERROR_FORMAT, err.Format());
        DisplaySetFault(FaultCode::kThreadBrMgmt);
    }
    ButtonSetMatterReady();
    DisplaySetServerReady();
}

extern "C" void app_main()
{
    // The button and the screen go first, so that a failure below can be seen and reset.
    InitButton();
    InitDisplay();

    // Initialize the ESP NVS layer.
    esp_err_t err = nvs_flash_init();
    if (err != ESP_OK)
    {
        ESP_LOGE(TAG, "nvs_flash_init() failed: %s", esp_err_to_name(err));
        DisplaySetFault(FaultCode::kNvs);
        return;
    }
    err = esp_event_loop_create_default();
    if (err != ESP_OK)
    {
        ESP_LOGE(TAG, "esp_event_loop_create_default() failed: %s", esp_err_to_name(err));
        DisplaySetFault(FaultCode::kEventLoop);
        return;
    }

    ESP_LOGI(TAG, "==================================================");
    ESP_LOGI(TAG, "chip-esp32-thread-br-example starting");
    ESP_LOGI(TAG, "==================================================");
    InitBootReason();

#if CHIP_DEVICE_CONFIG_ENABLE_WIFI
    if (DeviceLayer::Internal::ESP32Utils::InitWiFiStack() != CHIP_NO_ERROR)
    {
        ESP_LOGE(TAG, "Failed to initialize the Wi-Fi stack");
        DisplaySetFault(FaultCode::kWifi);
        return;
    }
#endif

    err = StartBorderRouterWeb();
    if (err != ESP_OK)
    {
        ESP_LOGE(TAG, "Failed to start the border router web server: %s", esp_err_to_name(err));
        // only HA's way in is lost: go on, so that Matter still works
        DisplaySetFault(FaultCode::kWebServer);
    }

#if CONFIG_ENABLE_CHIP_SHELL
#if CONFIG_OPENTHREAD_CLI
    chip::RegisterOpenThreadCliCommands();
#endif
    RegisterDebugShellCommands();
    chip::LaunchShell();
#endif // CONFIG_ENABLE_CHIP_SHELL

    DeviceLayer::SetDeviceInfoProvider(&gExampleDeviceInfoProvider);

    CHIPDeviceManager & deviceMgr = CHIPDeviceManager::GetInstance();
    CHIP_ERROR error              = deviceMgr.Init(&EchoCallbacks);
    DeviceCallbacksDelegate::Instance().SetAppDelegate(&sAppDeviceCallbacksDelegate);
    if (error != CHIP_NO_ERROR)
    {
        ESP_LOGE(TAG, "device.Init() failed: %" CHIP_ERROR_FORMAT, error.Format());
        DisplaySetFault(FaultCode::kMatterInit);
        return;
    }

#if CONFIG_ENABLE_ESP32_FACTORY_DATA_PROVIDER
    SetCommissionableDataProvider(&sFactoryDataProvider);
    SetDeviceAttestationCredentialsProvider(&sFactoryDataProvider);
#if CONFIG_ENABLE_ESP32_DEVICE_INSTANCE_INFO_PROVIDER
    SetDeviceInstanceInfoProvider(&sFactoryDataProvider);
#endif
#else
    SetDeviceAttestationCredentialsProvider(Examples::GetExampleDACProvider());
#endif // CONFIG_ENABLE_ESP32_FACTORY_DATA_PROVIDER
    esp_openthread_set_backbone_netif(esp_netif_get_handle_from_ifkey("WIFI_STA_DEF"));

    error = chip::DeviceLayer::PlatformMgr().ScheduleWork(InitServer, reinterpret_cast<intptr_t>(nullptr));
    if (error != CHIP_NO_ERROR)
    {
        ESP_LOGE(TAG, "Failed to schedule the server start-up: %" CHIP_ERROR_FORMAT, error.Format());
        DisplaySetFault(FaultCode::kServerStart);
    }
}

extern "C" void otSysProcessDrivers(otInstance * aInstance)
{
    (void) aInstance;
}
