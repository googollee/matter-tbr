// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Googol Lee
//
// DisplayState、RefreshPolicy、Canvas 和 DisplayLayout 的主机端单元测试。运行:make fw-test(不需要 ESP-IDF)。

#include <cstdint>
#include <cstdlib>
#include <cstdio>
#include <cstring>

extern "C" {
#include "../main/qrcodegen/qrcodegen.h"
}
#include "../main/include/Canvas.h"
#include "../main/include/DisplayLayout.h"
#include "../main/include/DisplayState.h"
#include "../main/include/RefreshPolicy.h"

static int sFailures = 0;
static int sChecks   = 0;

#define CHECK(cond)                                                                                                        \
    do                                                                                                                     \
    {                                                                                                                      \
        ++sChecks;                                                                                                         \
        if (!(cond))                                                                                                       \
        {                                                                                                                  \
            std::printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #cond);                                                    \
            ++sFailures;                                                                                                   \
        }                                                                                                                  \
    } while (0)

using S = DisplayState;

static DeviceSnapshot AllGood()
{
    DeviceSnapshot s;
    s.serverReady = s.commissioned = s.wifiConnected = s.threadDatasetPresent = s.threadAttached = s.borderRouterReady = true;
    return s;
}

static void ResolveEachState()
{
    DeviceSnapshot s = AllGood();
    CHECK(ResolveDisplayState(s) == S::kReady);

    s = AllGood();
    s.serverReady = false;
    CHECK(ResolveDisplayState(s) == S::kStarting);

    s = AllGood();
    s.commissioningWindowOpen = true;
    CHECK(ResolveDisplayState(s) == S::kPairing);

    s = AllGood();
    s.commissioned = false; // window closed but never paired
    CHECK(ResolveDisplayState(s) == S::kPairingWindowClosed);

    s.commissioningWindowOpen = true; // a short press of BOOT re-opens the window
    CHECK(ResolveDisplayState(s) == S::kPairing);

    s = AllGood();
    s.wifiConnected = false;
    CHECK(ResolveDisplayState(s) == S::kWifiConnecting);

    s = AllGood();
    s.threadDatasetPresent = false;
    s.threadAttached       = false;
    CHECK(ResolveDisplayState(s) == S::kNoNetwork);

    s = AllGood();
    s.threadAttached = false;
    CHECK(ResolveDisplayState(s) == S::kThreadAttaching);

    s = AllGood();
    s.borderRouterReady = false;
    CHECK(ResolveDisplayState(s) == S::kBorderRouterNotReady);

    s       = AllGood();
    s.fault = true;
    CHECK(ResolveDisplayState(s) == S::kFault);
}

static void FaultBeatsEverythingAndStartingBeatsTheRest()
{
    DeviceSnapshot s;
    s.fault = true;
    CHECK(ResolveDisplayState(s) == S::kFault);
    s.fault = false;
    s.commissioningWindowOpen = true; // server not ready yet: still "Starting"
    CHECK(ResolveDisplayState(s) == S::kStarting);
}

static void TextsMatchTheDesignTable()
{
    CHECK(std::strcmp(DisplayStateText(S::kStarting), "Starting") == 0);
    CHECK(std::strcmp(DisplayStateText(S::kPairing), "Pairing") == 0);
    CHECK(std::strcmp(DisplayStateText(S::kPairingWindowClosed), "Press BOOT") == 0);
    CHECK(std::strcmp(DisplayStateText(S::kWifiConnecting), "Wi-Fi...") == 0);
    CHECK(std::strcmp(DisplayStateText(S::kNoNetwork), "Setting") == 0);
    CHECK(std::strcmp(DisplayStateText(S::kThreadAttaching), "Thread...") == 0);
    CHECK(std::strcmp(DisplayStateText(S::kBorderRouterNotReady), "Not ready") == 0);
    CHECK(std::strcmp(DisplayStateText(S::kReady), "Ready") == 0);
    CHECK(std::strcmp(DisplayStateText(S::kFault), "FAULT") == 0);
    CHECK(DisplayStateShowsQr(S::kPairing));
    CHECK(!DisplayStateShowsQr(S::kReady));
    CHECK(!DisplayStateShowsQr(S::kPairingWindowClosed));
    CHECK(Canvas::FitScale("Press BOOT", 4) == 2);
}

static void FirstRefreshIsFullThenPartialUntilTenMinutes()
{
    RefreshPolicy p;
    CHECK(p.NextMode(0) == RefreshMode::kFull);
    p.MarkRefreshed(RefreshMode::kFull, 1000);
    CHECK(p.NextMode(1000) == RefreshMode::kPartial);
    CHECK(p.NextMode(1000 + RefreshPolicy::kFullRefreshIntervalMs - 1) == RefreshMode::kPartial);
    CHECK(p.NextMode(1000 + RefreshPolicy::kFullRefreshIntervalMs) == RefreshMode::kFull);
}

static void PartialRefreshDoesNotResetTheTimer()
{
    RefreshPolicy p;
    p.MarkRefreshed(RefreshMode::kFull, 0);
    p.MarkRefreshed(RefreshMode::kPartial, RefreshPolicy::kFullRefreshIntervalMs - 1000);
    CHECK(p.NextMode(RefreshPolicy::kFullRefreshIntervalMs) == RefreshMode::kFull);
    p.MarkRefreshed(RefreshMode::kFull, RefreshPolicy::kFullRefreshIntervalMs);
    CHECK(p.NextMode(RefreshPolicy::kFullRefreshIntervalMs + 1) == RefreshMode::kPartial);
}

static void CanvasPixelsAreMsbFirstRowMajor()
{
    Canvas c;
    CHECK(!c.Get(0, 0));
    c.Set(0, 0, true);
    c.Set(9, 1, true);
    CHECK(c.Data()[0] == 0x80);
    CHECK(c.Data()[(1 * Canvas::kWidth + 9) / 8] == (0x80 >> 1));
    c.Set(0, 0, false);
    CHECK(!c.Get(0, 0));
    c.Set(-1, 0, true); // out of range is ignored
    c.Set(0, Canvas::kHeight, true);
    CHECK(c.Data()[0] == 0x00);
}

static void CharIsDrawnFromTheFont()
{
    Canvas c;
    c.DrawChar(0, 0, 'A', 1);
    bool any = false;
    for (int y = 0; y < 8; ++y)
    {
        for (int x = 0; x < 8; ++x)
        {
            bool expected = (font8x8_basic[static_cast<unsigned char>('A')][y] & (1 << x)) != 0;
            CHECK(c.Get(x, y) == expected);
            any = any || expected;
        }
    }
    CHECK(any);
    Canvas d;
    d.DrawChar(0, 0, 'A', 3);
    CHECK(d.Get(0, 0) == c.Get(0, 0));
    CHECK(d.Get(3 * 3, 0) == c.Get(3, 0)); // scaled by 3
}

static void TextFitsAndIsCentred()
{
    // "Not ready" is 9 characters: 200 / 72 = scale 2
    CHECK(Canvas::FitScale("Not ready", 4) == 2);
    CHECK(Canvas::FitScale("Ready", 4) == 4);
    CHECK(Canvas::FitScale("Ready", 3) == 3);
    CHECK(Canvas::FitScale("a-very-long-string-that-never-fits", 4) == 1);
    Canvas c;
    c.DrawTextCentered(0, "Ready", 4);
    int left = Canvas::kWidth, right = -1;
    for (int y = 0; y < 32; ++y)
    {
        for (int x = 0; x < Canvas::kWidth; ++x)
        {
            if (c.Get(x, y))
            {
                left  = x < left ? x : left;
                right = x > right ? x : right;
            }
        }
    }
    CHECK(left >= 0 && right < Canvas::kWidth);
    CHECK(std::abs(left - (Canvas::kWidth - 1 - right)) <= 4 * 8); // glyph padding only
}

static void NonPairingStateHasNoQr()
{
    Canvas c;
    bool called = false;
    RenderDisplayState(c, S::kReady, 25, [&](int, int) { called = true; return true; });
    CHECK(!called);
}

static void PairingStateDrawsQrBelowTheText()
{
    // A real Matter pairing string is 22 characters.
    const char * payload = "MT:Y.K9042C00KA0648G00";
    uint8_t qr[qrcodegen_BUFFER_LEN_FOR_VERSION(5)];
    uint8_t temp[qrcodegen_BUFFER_LEN_FOR_VERSION(5)];
    CHECK(qrcodegen_encodeText(payload, temp, qr, qrcodegen_Ecc_LOW, 1, 5, qrcodegen_Mask_AUTO, true));
    int size = qrcodegen_getSize(qr);
    CHECK(size >= 21 && size <= 37);

    Canvas c;
    RenderDisplayState(c, S::kPairing, size, [&](int x, int y) { return qrcodegen_getModule(qr, x, y); });
    // find the bounding box of the code under the text (the finder pattern makes the top-left module black)
    int px = (Canvas::kHeight - (kDisplayMargin + 8 * 3 + kDisplayMargin)) / (size + 8);
    int x0 = (Canvas::kWidth - size * px) / 2;
    int y0 = kDisplayMargin + 8 * 3 + kDisplayMargin + 4 * px;
    CHECK(px >= 4);
    CHECK(c.Get(x0, y0));                              // top-left finder module is black
    CHECK(c.Get(x0 + (size - 1) * px, y0));            // top-right finder
    CHECK(c.Get(x0, y0 + (size - 1) * px));            // bottom-left finder
    CHECK(x0 + size * px <= Canvas::kWidth);
    CHECK(y0 + size * px + 4 * px <= Canvas::kHeight); // quiet zone below fits
    // the quiet zone around the code stays white
    bool white = true;
    for (int x = x0 - 4 * px; x < x0 + (size + 4) * px; ++x)
    {
        white = white && !c.Get(x, y0 - 1);
    }
    CHECK(white);
}

int main()
{
    ResolveEachState();
    FaultBeatsEverythingAndStartingBeatsTheRest();
    TextsMatchTheDesignTable();
    FirstRefreshIsFullThenPartialUntilTenMinutes();
    PartialRefreshDoesNotResetTheTimer();
    CanvasPixelsAreMsbFirstRowMajor();
    CharIsDrawnFromTheFont();
    TextFitsAndIsCentred();
    NonPairingStateHasNoQr();
    PairingStateDrawsQrBelowTheText();
    std::printf("%d checks, %d failures\n", sChecks, sFailures);
    return sFailures == 0 ? 0 : 1;
}
