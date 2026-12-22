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
 * @file Display.cpp
 *
 * See Display.h. Wiring (J4 on the ESP Thread BR board): MOSI GPIO15, SCK GPIO16, CS GPIO9, DC GPIO14,
 * RST GPIO21, BUSY GPIO47.
 *
 **/

#include "Display.h"

#include "Canvas.h"
#include "DisplayLayout.h"
#include "DisplayState.h"
#include "RefreshPolicy.h"
#include "qrcodegen/qrcodegen.h"
#include "ssd1681_waveshare_1in54_lut.h"

#include <atomic>
#include <cstring>

#include <driver/gpio.h>
#include <driver/spi_master.h>
#include <esp_heap_caps.h>
#include <esp_lcd_panel_io.h>
#include <esp_lcd_panel_ops.h>
#include <esp_lcd_panel_ssd1681.h>
#include <esp_lcd_panel_vendor.h>
#include <esp_log.h>
#include <esp_netif.h>
#include <esp_openthread.h>
#include <esp_openthread_lock.h>
#include <esp_timer.h>
#include <esp_wifi.h>
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>
#include <freertos/task.h>
#include <lwip/sockets.h>
#include <openthread/dataset.h>
#include <openthread/thread.h>

#include <app/server/Server.h>
#include <platform/CHIPDeviceLayer.h>
#include <platform/ConnectivityManager.h>
#include <setup_payload/OnboardingCodesUtil.h>
#include <setup_payload/QRCodeSetupPayloadGenerator.h>

#include "sdkconfig.h"

static const char TAG[] = "display";

namespace {

constexpr gpio_num_t kPinMosi = GPIO_NUM_15;
constexpr gpio_num_t kPinSck  = GPIO_NUM_16;
constexpr gpio_num_t kPinCs   = GPIO_NUM_9;
constexpr gpio_num_t kPinDc   = GPIO_NUM_14;
constexpr gpio_num_t kPinRst  = GPIO_NUM_21;
constexpr gpio_num_t kPinBusy = GPIO_NUM_47;

constexpr int kSpiClockHz            = 1000 * 1000;
constexpr TickType_t kPollInterval   = pdMS_TO_TICKS(1000);
constexpr TickType_t kRefreshTimeout = pdMS_TO_TICKS(10 * 1000);
constexpr int kPollsPerRefreshRetry  = 30; // after a failed refresh, wait this many polls before trying again

std::atomic<bool> sFault{ false };
std::atomic<int> sFaultCode{ static_cast<int>(FaultCode::kNone) };
std::atomic<bool> sServerReady{ false };
std::atomic<bool> sBorderRouterReady{ false };

esp_lcd_panel_handle_t sPanel = nullptr;
SemaphoreHandle_t sRefreshDone = nullptr;
Canvas sCanvas;

bool OnRefreshDone(const esp_lcd_panel_handle_t, const void *, void * userData)
{
    BaseType_t woken = pdFALSE;
    xSemaphoreGiveFromISR(static_cast<SemaphoreHandle_t>(userData), &woken);
    return woken == pdTRUE;
}

bool InitPanel()
{
    spi_bus_config_t bus = {};
    bus.sclk_io_num      = kPinSck;
    bus.mosi_io_num      = kPinMosi;
    bus.miso_io_num      = -1;
    bus.quadwp_io_num    = -1;
    bus.quadhd_io_num    = -1;
    bus.max_transfer_sz  = Canvas::kBytes + 16;
    if (spi_bus_initialize(SPI2_HOST, &bus, SPI_DMA_CH_AUTO) != ESP_OK)
    {
        ESP_LOGE(TAG, "spi_bus_initialize failed");
        return false;
    }

    esp_lcd_panel_io_handle_t io     = nullptr;
    esp_lcd_panel_io_spi_config_t ioCfg = {};
    ioCfg.dc_gpio_num       = kPinDc;
    ioCfg.cs_gpio_num       = kPinCs;
    ioCfg.pclk_hz           = kSpiClockHz;
    ioCfg.lcd_cmd_bits      = 8;
    ioCfg.lcd_param_bits    = 8;
    ioCfg.spi_mode          = 0;
    ioCfg.trans_queue_depth = 10;
    if (esp_lcd_new_panel_io_spi(static_cast<esp_lcd_spi_bus_handle_t>(SPI2_HOST), &ioCfg, &io) != ESP_OK)
    {
        ESP_LOGE(TAG, "esp_lcd_new_panel_io_spi failed");
        return false;
    }

    // esp_lcd_new_panel_ssd1681() registers a GPIO interrupt handler, which needs the ISR service. The BOOT button
    // installs it too, so "already installed" is fine.
    esp_err_t err = gpio_install_isr_service(0);
    if (err != ESP_OK && err != ESP_ERR_INVALID_STATE)
    {
        ESP_LOGE(TAG, "gpio_install_isr_service failed: %s", esp_err_to_name(err));
        return false;
    }

    esp_lcd_ssd1681_config_t epaperCfg = {};
    epaperCfg.busy_gpio_num            = kPinBusy;
    epaperCfg.non_copy_mode            = false;
    esp_lcd_panel_dev_config_t panelCfg = {};
    panelCfg.reset_gpio_num            = kPinRst;
    panelCfg.flags.reset_active_high   = false;
    panelCfg.vendor_config             = &epaperCfg;
    if (esp_lcd_new_panel_ssd1681(io, &panelCfg, &sPanel) != ESP_OK)
    {
        ESP_LOGE(TAG, "esp_lcd_new_panel_ssd1681 failed");
        return false;
    }

    sRefreshDone = xSemaphoreCreateBinary();
    epaper_panel_callbacks_t cbs = {};
    cbs.on_epaper_refresh_done   = OnRefreshDone;
    epaper_panel_register_event_callbacks(sPanel, &cbs, sRefreshDone);
    return true;
}

// Wakes the panel (it sleeps between refreshes), draws the canvas and waits for the refresh to finish, then puts
// the panel back to sleep. Returns false if anything failed.
bool Refresh(RefreshMode mode)
{
    if (esp_lcd_panel_reset(sPanel) != ESP_OK)
    {
        return false;
    }
    vTaskDelay(pdMS_TO_TICKS(100));
    if (esp_lcd_panel_init(sPanel) != ESP_OK || esp_lcd_panel_disp_on_off(sPanel, true) != ESP_OK)
    {
        return false;
    }
    vTaskDelay(pdMS_TO_TICKS(100));
    if (mode == RefreshMode::kPartial)
    {
        // Built-in waveform = full refresh; the Waveshare fast waveform is the partial one.
        epaper_panel_set_custom_lut(sPanel, SSD1681_WAVESHARE_1IN54_V2_LUT_FAST_REFRESH, 159);
    }

    // The SSD1681 has a black and a red RAM; this screen is black and white, keep the red one empty.
    static uint8_t * sEmpty = static_cast<uint8_t *>(heap_caps_calloc(1, Canvas::kBytes, MALLOC_CAP_DMA));
    if (sEmpty == nullptr)
    {
        return false;
    }
    epaper_panel_set_bitmap_color(sPanel, SSD1681_EPAPER_BITMAP_RED);
    esp_lcd_panel_draw_bitmap(sPanel, 0, 0, Canvas::kWidth, Canvas::kHeight, sEmpty);
    epaper_panel_set_bitmap_color(sPanel, SSD1681_EPAPER_BITMAP_BLACK);

    xSemaphoreTake(sRefreshDone, 0); // drop a stale give
    bool ok = esp_lcd_panel_draw_bitmap(sPanel, 0, 0, Canvas::kWidth, Canvas::kHeight, sCanvas.Data()) == ESP_OK &&
        epaper_panel_refresh_screen(sPanel) == ESP_OK && xSemaphoreTake(sRefreshDone, kRefreshTimeout) == pdTRUE;
    esp_lcd_panel_disp_on_off(sPanel, false); // sleep
    return ok;
}

// The addresses of the Wi-Fi interface; the Thread interface is not looked at.
void ReadWifiAddresses(DeviceSnapshot & s)
{
    esp_netif_t * netif = esp_netif_get_handle_from_ifkey("WIFI_STA_DEF");
    if (netif == nullptr)
    {
        return;
    }
    esp_netif_ip_info_t info = {};
    if (esp_netif_get_ip_info(netif, &info) == ESP_OK && info.ip.addr != 0)
    {
        esp_ip4addr_ntoa(&info.ip, s.ipv4, sizeof(s.ipv4));
    }
    esp_ip6_addr_t addresses[CONFIG_LWIP_IPV6_NUM_ADDRESSES];
    const int count = esp_netif_get_all_preferred_ip6(netif, addresses);
    int best        = 0;
    for (int i = 0; i < count; ++i)
    {
        // the address is in network byte order, so its first byte comes first in memory
        const uint8_t * bytes = reinterpret_cast<const uint8_t *>(addresses[i].addr);
        const int rank        = Ipv6DisplayRank(bytes[0], bytes[1]);
        if (rank > best && inet_ntop(AF_INET6, addresses[i].addr, s.ipv6, sizeof(s.ipv6)) != nullptr)
        {
            best = rank;
        }
    }
}

// Reads the Matter and OpenThread stacks. Only touches a stack once it is up.
DeviceSnapshot TakeSnapshot()
{
    DeviceSnapshot s;
    s.fault       = sFault.load();
    s.faultCode   = static_cast<FaultCode>(sFaultCode.load());
    s.serverReady = sServerReady.load();
    s.borderRouterReady = sBorderRouterReady.load();
    if (s.serverReady)
    {
        chip::DeviceLayer::PlatformMgr().LockChipStack();
        chip::Server & server    = chip::Server::GetInstance();
        s.commissioned           = server.GetFabricTable().FabricCount() > 0;
        s.commissioningWindowOpen = server.GetCommissioningWindowManager().IsCommissioningWindowOpen();
        s.wifiConnected          = chip::DeviceLayer::ConnectivityMgr().IsWiFiStationConnected();
        chip::DeviceLayer::PlatformMgr().UnlockChipStack();
        wifi_ap_record_t ap;
        if (s.wifiConnected && esp_wifi_sta_get_ap_info(&ap) == ESP_OK)
        {
            std::strncpy(s.wifiName, reinterpret_cast<const char *>(ap.ssid), sizeof(s.wifiName) - 1);
        }
        if (s.wifiConnected)
        {
            ReadWifiAddresses(s);
        }
    }
    otInstance * ot = esp_openthread_get_instance();
    if (ot != nullptr && esp_openthread_lock_acquire(pdMS_TO_TICKS(100)))
    {
        s.threadDatasetPresent = otDatasetIsCommissioned(ot);
        otOperationalDataset dataset;
        if (s.threadDatasetPresent && otDatasetGetActive(ot, &dataset) == OT_ERROR_NONE &&
            dataset.mComponents.mIsNetworkNamePresent)
        {
            std::strncpy(s.threadName, dataset.mNetworkName.m8, sizeof(s.threadName) - 1);
        }
        otDeviceRole role      = otThreadGetDeviceRole(ot);
        s.threadAttached       = role == OT_DEVICE_ROLE_CHILD || role == OT_DEVICE_ROLE_ROUTER || role == OT_DEVICE_ROLE_LEADER;
        esp_openthread_lock_release();
    }
    return s;
}

// The pairing QR code as a module matrix. Returns the number of modules per side, 0 if it could not be made.
int MakePairingQr(uint8_t * qr, uint8_t * temp)
{
    char payload[chip::QRCodeBasicSetupPayloadGenerator::kMaxQRCodeBase38RepresentationLength + 1] = {};
    chip::MutableCharSpan span(payload);
    chip::DeviceLayer::PlatformMgr().LockChipStack();
    CHIP_ERROR err = GetQRCode(span, chip::RendezvousInformationFlags(CONFIG_RENDEZVOUS_MODE));
    chip::DeviceLayer::PlatformMgr().UnlockChipStack();
    if (err != CHIP_NO_ERROR)
    {
        ESP_LOGE(TAG, "GetQRCode failed: %" CHIP_ERROR_FORMAT, err.Format());
        return 0;
    }
    payload[span.size()] = 0;
    // Version 1-5 is enough for a Matter pairing string at low error correction, and keeps the modules large.
    if (!qrcodegen_encodeText(payload, temp, qr, qrcodegen_Ecc_LOW, 1, 5, qrcodegen_Mask_AUTO, true))
    {
        ESP_LOGE(TAG, "qrcodegen_encodeText failed");
        return 0;
    }
    return qrcodegen_getSize(qr);
}

void DisplayTask(void *)
{
    static uint8_t qr[qrcodegen_BUFFER_LEN_FOR_VERSION(5)];
    static uint8_t temp[qrcodegen_BUFFER_LEN_FOR_VERSION(5)];

    if (!InitPanel())
    {
        ESP_LOGE(TAG, "display disabled: panel init failed");
        vTaskDelete(nullptr);
        return;
    }

    RefreshPolicy policy;
    bool drawn = false;
    DisplayState shown = DisplayState::kStarting;
    DisplayLines shownLines;
    int waitPolls = 0;
    for (;; vTaskDelay(kPollInterval))
    {
        if (waitPolls > 0)
        {
            --waitPolls;
            continue;
        }
        DeviceSnapshot snapshot = TakeSnapshot();
        DisplayState state      = ResolveDisplayState(snapshot);
        // the pairing screen has no network lines, so a changed name must not redraw it
        DisplayLines lines = DisplayStateShowsQr(state) ? DisplayLines() : FormatNetworkLines(state, snapshot);
        if (drawn && state == shown && lines == shownLines)
        {
            continue;
        }
        int qrSize = DisplayStateShowsQr(state) ? MakePairingQr(qr, temp) : 0;
        if (DisplayStateShowsQr(state) && qrSize == 0)
        {
            // no pairing code to show: report it, the next poll draws the FAULT screen
            DisplaySetFault(FaultCode::kQrCode);
            continue;
        }
        RenderDisplayState(sCanvas, state, lines, qrSize, [&](int x, int y) { return qrcodegen_getModule(qr, x, y); });
        uint64_t now     = static_cast<uint64_t>(esp_timer_get_time()) / 1000;
        RefreshMode mode = policy.NextMode(now);
        ESP_LOGI(TAG, "show \"%s\" (%s refresh)", DisplayStateText(state), mode == RefreshMode::kFull ? "full" : "partial");
        if (Refresh(mode))
        {
            policy.MarkRefreshed(mode, now);
            shown      = state;
            shownLines = lines;
            drawn      = true;
        }
        else
        {
            ESP_LOGE(TAG, "refresh failed, retrying later");
            waitPolls = kPollsPerRefreshRetry;
        }
    }
}

} // namespace

void InitDisplay()
{
#if CONFIG_EPAPER_DISPLAY
    xTaskCreate(DisplayTask, "display", 6144, nullptr, 3, nullptr);
#endif
}

void DisplaySetServerReady()
{
    sServerReady = true;
}

void DisplaySetBorderRouterReady()
{
    sBorderRouterReady = true;
}

void DisplaySetFault(FaultCode why)
{
    int none = static_cast<int>(FaultCode::kNone);
    sFaultCode.compare_exchange_strong(none, static_cast<int>(why)); // keep the first reason
    sFault = true;
}
