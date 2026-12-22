// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Googol Lee
//
// DisplayState、RefreshPolicy、Canvas 和 DisplayLayout 的主机端单元测试。运行:make fw-test(不需要 ESP-IDF)。

#include <cstdint>
#include <cstdlib>
#include <cstdio>
#include <cstring>
#include <initializer_list>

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

static bool Hint(DisplayState st, const char * want)
{
    return std::strcmp(DisplayStateContent(st).hint, want) == 0;
}

// A snapshot that resolves to `st`, with a Wi-Fi and a Thread network name where the device would know them.
static DeviceSnapshot SnapshotFor(DisplayState st)
{
    DeviceSnapshot s = AllGood();
    std::strcpy(s.wifiName, "HomeNet");
    std::strcpy(s.threadName, "MyThread");
    switch (st)
    {
    case S::kStarting:
        s = DeviceSnapshot();
        break;
    case S::kPairing:
        s.commissioningWindowOpen = true;
        break;
    case S::kPairingWindowClosed:
        s = DeviceSnapshot();
        s.serverReady = true;
        break;
    case S::kWifiConnecting:
        s.wifiConnected = false;
        break;
    case S::kNoNetwork:
        s.threadDatasetPresent = s.threadAttached = false;
        break;
    case S::kThreadAttaching:
        s.threadAttached = false;
        break;
    case S::kBorderRouterNotReady:
        s.borderRouterReady = false;
        break;
    case S::kReady:
        break;
    case S::kFault:
        s.fault = true;
        break;
    }
    return s;
}

static void TextsMatchTheDesignTable()
{
    CHECK(std::strcmp(DisplayStateText(S::kStarting), "Starting") == 0);
    CHECK(Hint(S::kStarting, "Please wait"));
    CHECK(std::strcmp(DisplayStateText(S::kPairing), "Pairing") == 0);
    CHECK(Hint(S::kPairing, "Scan with HA app"));
    CHECK(std::strcmp(DisplayStateText(S::kPairingWindowClosed), "Not paired") == 0);
    CHECK(Hint(S::kPairingWindowClosed, "Press BOOT to pair"));
    CHECK(std::strcmp(DisplayStateText(S::kWifiConnecting), "Wi-Fi") == 0);
    CHECK(Hint(S::kWifiConnecting, "Please wait"));
    CHECK(std::strcmp(DisplayStateText(S::kNoNetwork), "No Thread") == 0);
    CHECK(Hint(S::kNoNetwork, "Add OTBR(http://IP)"));
    CHECK(std::strcmp(DisplayStateContent(S::kNoNetwork).hint2, "in HA") == 0);
    CHECK(std::strcmp(DisplayStateContent(S::kReady).hint2, "") == 0);
    CHECK(std::strcmp(DisplayStateText(S::kThreadAttaching), "Thread") == 0);
    CHECK(Hint(S::kThreadAttaching, "Joining network..."));
    CHECK(std::strcmp(DisplayStateText(S::kBorderRouterNotReady), "Not ready") == 0);
    CHECK(Hint(S::kBorderRouterNotReady, "Router starting"));
    CHECK(std::strcmp(DisplayStateText(S::kReady), "Ready") == 0);
    CHECK(Hint(S::kReady, "All OK"));
    CHECK(std::strcmp(DisplayStateText(S::kFault), "FAULT") == 0);
    CHECK(Hint(S::kFault, "Reboot, or hold BOOT 5s"));
    CHECK(DisplayStateShowsQr(S::kPairing));
    CHECK(!DisplayStateShowsQr(S::kReady));
    CHECK(!DisplayStateShowsQr(S::kPairingWindowClosed));
    CHECK(Canvas::TextWidth("Not paired", kTitleFont) == 160);
}

static void EveryLineFitsTheScreen()
{
    const S all[] = { S::kStarting, S::kPairing, S::kPairingWindowClosed, S::kWifiConnecting, S::kNoNetwork,
                      S::kThreadAttaching, S::kBorderRouterNotReady, S::kReady, S::kFault };
    for (S st : all)
    {
        DisplayContent c = DisplayStateContent(st);
        CHECK(Canvas::TextWidth(c.title, kTitleFont) <= Canvas::kWidth);
        CHECK(static_cast<int>(std::strlen(c.hint)) <= kMaxLineChars);
        CHECK(static_cast<int>(std::strlen(c.hint2)) <= kMaxLineChars);
        CHECK(2 * kDisplayMargin + kMaxLineChars * kBodyFont.width <= Canvas::kWidth);
    }
}

static void NetworkLinesShowNamesAndStatus()
{
    DisplayLines l = FormatNetworkLines(S::kReady, SnapshotFor(S::kReady));
    CHECK(std::strcmp(l.wifi, "WiFi: HomeNet") == 0);
    CHECK(std::strcmp(l.thread, "Thread: MyThread") == 0);

    l = FormatNetworkLines(S::kStarting, SnapshotFor(S::kStarting));
    CHECK(std::strcmp(l.wifi, "WiFi: --") == 0);
    CHECK(std::strcmp(l.thread, "Thread: --") == 0);

    l = FormatNetworkLines(S::kPairingWindowClosed, SnapshotFor(S::kPairingWindowClosed));
    CHECK(std::strcmp(l.wifi, "WiFi: --") == 0);

    l = FormatNetworkLines(S::kWifiConnecting, SnapshotFor(S::kWifiConnecting));
    CHECK(std::strcmp(l.wifi, "WiFi: Connecting") == 0);
    CHECK(std::strcmp(l.thread, "Thread: MyThread") == 0 || std::strcmp(l.thread, "Thread: --") == 0);

    l = FormatNetworkLines(S::kNoNetwork, SnapshotFor(S::kNoNetwork));
    CHECK(std::strcmp(l.wifi, "WiFi: HomeNet") == 0);
    CHECK(l.thread[0] == '\0'); // no Thread line while there is no network

    // Thread attaching still shows the network name, the border router state does not change the lines
    l = FormatNetworkLines(S::kThreadAttaching, SnapshotFor(S::kThreadAttaching));
    CHECK(std::strcmp(l.thread, "Thread: MyThread") == 0);
    l = FormatNetworkLines(S::kBorderRouterNotReady, SnapshotFor(S::kBorderRouterNotReady));
    CHECK(std::strcmp(l.thread, "Thread: MyThread") == 0);

    // connected, but the name could not be read
    DeviceSnapshot s = SnapshotFor(S::kReady);
    s.wifiName[0]    = '\0';
    s.threadName[0]  = '\0';
    l                = FormatNetworkLines(S::kReady, s);
    CHECK(std::strcmp(l.wifi, "WiFi: Connected") == 0);
    CHECK(std::strcmp(l.thread, "Thread: --") == 0);
}

static void LongNamesAreCutToFitTheLine()
{
    DeviceSnapshot s = SnapshotFor(S::kReady);
    // a 32 character SSID: 17 characters are shown, 15 of the name and two dots
    std::strcpy(s.wifiName, "0123456789abcdefghijklmnopqrstuv");
    // a 16 character Thread network name: 15 characters are shown, 13 of the name and two dots
    std::strcpy(s.threadName, "0123456789abcdef");
    DisplayLines l = FormatNetworkLines(S::kReady, s);
    CHECK(std::strcmp(l.wifi, "WiFi: 0123456789abcde..") == 0);
    CHECK(std::strcmp(l.thread, "Thread: 0123456789abc..") == 0);
    CHECK(static_cast<int>(std::strlen(l.wifi)) == kMaxLineChars);
    CHECK(static_cast<int>(std::strlen(l.thread)) == kMaxLineChars);
    // names that fit are not touched, exactly 17 and 15 characters
    std::strcpy(s.wifiName, "0123456789abcdefg");
    std::strcpy(s.threadName, "0123456789abcde");
    l = FormatNetworkLines(S::kReady, s);
    CHECK(std::strcmp(l.wifi, "WiFi: 0123456789abcdefg") == 0);
    CHECK(std::strcmp(l.thread, "Thread: 0123456789abcde") == 0);
}

static int CountBlack(const Canvas & c, int y0, int y1)
{
    int n = 0;
    for (int y = y0; y < y1; ++y)
    {
        for (int x = 0; x < Canvas::kWidth; ++x)
        {
            n += c.Get(x, y) ? 1 : 0;
        }
    }
    return n;
}

static void IpLinesPreferIpv4AndNeverCutIpv6()
{
    DeviceSnapshot s = SnapshotFor(S::kReady);
    DisplayLines l   = FormatNetworkLines(S::kReady, s);
    CHECK(std::strcmp(l.ip, "IP: --") == 0);
    CHECK(l.ip2[0] == '\0');

    std::strcpy(s.ipv4, "192.168.100.200");
    std::strcpy(s.ipv6, "fd00::1");
    l = FormatNetworkLines(S::kReady, s);
    CHECK(std::strcmp(l.ip, "IP: 192.168.100.200") == 0);
    CHECK(l.ip2[0] == '\0');

    s.ipv4[0] = '\0';
    l         = FormatNetworkLines(S::kReady, s);
    CHECK(std::strcmp(l.ip, "fd00::1") == 0);
    CHECK(l.ip2[0] == '\0');

    // exactly one line
    std::strcpy(s.ipv6, "fd12:3456:789a:1::abcde");
    CHECK(static_cast<int>(std::strlen(s.ipv6)) == kMaxLineChars);
    l = FormatNetworkLines(S::kReady, s);
    CHECK(std::strcmp(l.ip, s.ipv6) == 0);
    CHECK(l.ip2[0] == '\0');

    // the longest form: two lines, broken after a colon, nothing lost
    std::strcpy(s.ipv6, "2408:8207:1234:5678:abcd:ef01:2345:6789");
    l = FormatNetworkLines(S::kReady, s);
    CHECK(std::strcmp(l.ip, "2408:8207:1234:5678:") == 0);
    CHECK(std::strcmp(l.ip2, "abcd:ef01:2345:6789") == 0);

    // an IP change redraws the screen
    DisplayLines before = l;
    s.ipv6[std::strlen(s.ipv6) - 1] = '0';
    CHECK(FormatNetworkLines(S::kReady, s) != before);

    // five lines still leave margin above and below
    Canvas c;
    RenderDisplayState(c, S::kReady, l, 0, [](int, int) { return false; });
    CHECK(CountBlack(c, 0, kDisplayMargin) == 0);
    CHECK(CountBlack(c, Canvas::kHeight - kDisplayMargin, Canvas::kHeight) == 0);
}

static void NoThreadStateKeepsIpv4OnOneLineAndPutsIpv6UnderIpLabel()
{
    DeviceSnapshot s = SnapshotFor(S::kNoNetwork);
    DisplayLines l   = FormatNetworkLines(S::kNoNetwork, s);
    CHECK(std::strcmp(l.ip, "IP: --") == 0);
    CHECK(l.ipLabel[0] == '\0');

    std::strcpy(s.ipv4, "192.168.100.200");
    std::strcpy(s.ipv6, "2408:8207:1234:5678:abcd:ef01:2345:6789");
    l = FormatNetworkLines(S::kNoNetwork, s);
    CHECK(std::strcmp(l.ip, "IP: 192.168.100.200") == 0);
    CHECK(l.ipLabel[0] == '\0');
    CHECK(l.ip2[0] == '\0');
    CHECK(l.thread[0] == '\0');

    // the longest IPv6 address: "IP:" on its own line, the address on the two lines below it, nothing lost
    s.ipv4[0] = '\0';
    l         = FormatNetworkLines(S::kNoNetwork, s);
    CHECK(std::strcmp(l.ipLabel, "IP:") == 0);
    CHECK(std::strcmp(l.ip, "2408:8207:1234:5678:") == 0);
    CHECK(std::strcmp(l.ip2, "abcd:ef01:2345:6789") == 0);

    // every other state keeps the address without a label
    l = FormatNetworkLines(S::kReady, s);
    CHECK(l.ipLabel[0] == '\0');
    CHECK(std::strcmp(l.ip, "2408:8207:1234:5678:") == 0);
    CHECK(std::strcmp(l.thread, "Thread: MyThread") == 0 || std::strcmp(l.thread, "Thread: --") == 0);

    // six lines (Wi-Fi, "IP:", two address lines, two description lines) still leave margin above and below
    l = FormatNetworkLines(S::kNoNetwork, s);
    Canvas c;
    RenderDisplayState(c, S::kNoNetwork, l, 0, [](int, int) { return false; });
    CHECK(CountBlack(c, 0, kDisplayMargin) == 0);
    CHECK(CountBlack(c, Canvas::kHeight - kDisplayMargin, Canvas::kHeight) == 0);
    CHECK(CountBlack(c, 0, Canvas::kHeight) > 0);
}

static void FaultScreenShowsWhyOnItsOwnLine()
{
    const FaultCode all[] = { FaultCode::kNvs,         FaultCode::kEventLoop,    FaultCode::kWifi,
                              FaultCode::kWebServer,   FaultCode::kMatterInit,   FaultCode::kServerStart,
                              FaultCode::kThreadBrMgmt, FaultCode::kBorderRouter, FaultCode::kQrCode };
    DeviceSnapshot s      = SnapshotFor(S::kFault);
    for (FaultCode code : all)
    {
        CHECK(FaultCodeText(code)[0] != '\0');
        s.faultCode    = code;
        DisplayLines l = FormatNetworkLines(S::kFault, s);
        CHECK(std::strncmp(l.fault, "Error: ", 7) == 0);
        CHECK(std::strcmp(l.fault + 7, FaultCodeText(code)) == 0);
        CHECK(static_cast<int>(std::strlen(l.fault)) <= kMaxLineChars);
    }

    // the reason is part of what is drawn, so a new one redraws the screen
    s.faultCode     = FaultCode::kNvs;
    DisplayLines a  = FormatNetworkLines(S::kFault, s);
    s.faultCode     = FaultCode::kWifi;
    CHECK(FormatNetworkLines(S::kFault, s) != a);

    // no reason, or not in the FAULT state: no line
    s.faultCode = FaultCode::kNone;
    CHECK(FormatNetworkLines(S::kFault, s).fault[0] == '\0');
    s.faultCode = FaultCode::kNvs;
    CHECK(FormatNetworkLines(S::kReady, s).fault[0] == '\0');

    // the worst case, a two line IPv6 address: six lines, still margin above and below
    std::strcpy(s.ipv6, "2408:8207:1234:5678:abcd:ef01:2345:6789");
    DisplayLines l = FormatNetworkLines(S::kFault, s);
    CHECK(l.ip2[0] != '\0');
    Canvas c;
    RenderDisplayState(c, S::kFault, l, 0, [](int, int) { return false; });
    CHECK(CountBlack(c, 0, kDisplayMargin) == 0);
    CHECK(CountBlack(c, Canvas::kHeight - kDisplayMargin, Canvas::kHeight) == 0);
    CHECK(CountBlack(c, 0, Canvas::kHeight) > 0);
}

static void Ipv6AddressesAreRankedUniqueLocalGlobalLinkLocal()
{
    CHECK(Ipv6DisplayRank(0xFD, 0x00) > Ipv6DisplayRank(0x24, 0x08));
    CHECK(Ipv6DisplayRank(0x24, 0x08) > Ipv6DisplayRank(0xFE, 0x80));
    CHECK(Ipv6DisplayRank(0xFC, 0x00) == Ipv6DisplayRank(0xFD, 0x00));
    CHECK(Ipv6DisplayRank(0x20, 0x01) > 0);
    CHECK(Ipv6DisplayRank(0x3F, 0xFF) > 0);
    CHECK(Ipv6DisplayRank(0xFE, 0x80) > 0); // link-local, fe80::/10
    CHECK(Ipv6DisplayRank(0xFE, 0xBF) > 0);
    CHECK(Ipv6DisplayRank(0xFE, 0xC0) == 0); // site-local, deprecated
    CHECK(Ipv6DisplayRank(0xFF, 0x02) == 0); // multicast
    CHECK(Ipv6DisplayRank(0x00, 0x00) == 0);
}

static void EveryStateDrawsInsideTheScreenAndLooksDifferent()
{
    const S all[] = { S::kStarting, S::kPairing, S::kPairingWindowClosed, S::kWifiConnecting, S::kNoNetwork,
                      S::kThreadAttaching, S::kBorderRouterNotReady, S::kReady, S::kFault };
    static Canvas shots[9];
    for (int i = 0; i < 9; ++i)
    {
        DeviceSnapshot snap = SnapshotFor(all[i]);
        CHECK(ResolveDisplayState(snap) == all[i]);
        RenderDisplayState(shots[i], all[i], FormatNetworkLines(all[i], snap), 0, [](int, int) { return false; });
        CHECK(CountBlack(shots[i], 0, Canvas::kHeight) > 0);
        for (int j = 0; j < i; ++j)
        {
            CHECK(std::memcmp(shots[i].Data(), shots[j].Data(), Canvas::kBytes) != 0);
        }
        // title and the lines leave margin above and below
        CHECK(CountBlack(shots[i], 0, kDisplayMargin) == 0);
        CHECK(CountBlack(shots[i], Canvas::kHeight - kDisplayMargin, Canvas::kHeight) == 0);
    }
}

static void NetworkLinesAreLeftAlignedUnderTheTitle()
{
    Canvas c;
    DeviceSnapshot snap = SnapshotFor(S::kReady);
    RenderDisplayState(c, S::kReady, FormatNetworkLines(S::kReady, snap), 0, [](int, int) { return false; });
    int height = kTitleFont.height + kTitleGap + 4 * kBodyFont.height + 3 * kLineGap;
    int top    = (Canvas::kHeight - height) / 2;
    int lines  = top + kTitleFont.height + kTitleGap;
    // the leftmost black pixel of each of the four lines is at or right of the margin, and the lines start together
    int firstX[4];
    for (int i = 0; i < 4; ++i)
    {
        int y0    = lines + i * (kBodyFont.height + kLineGap);
        firstX[i] = Canvas::kWidth;
        for (int y = y0; y < y0 + kBodyFont.height; ++y)
        {
            for (int x = 0; x < Canvas::kWidth; ++x)
            {
                if (c.Get(x, y) && x < firstX[i])
                {
                    firstX[i] = x;
                }
            }
        }
        CHECK(firstX[i] >= kDisplayMargin);
        CHECK(firstX[i] < kDisplayMargin + kBodyFont.width); // starts in the first character cell
    }
    // the title is centred, not at the left margin
    int titleLeft = Canvas::kWidth;
    for (int y = top; y < top + kTitleFont.height; ++y)
    {
        for (int x = 0; x < Canvas::kWidth; ++x)
        {
            if (c.Get(x, y) && x < titleLeft)
            {
                titleLeft = x;
            }
        }
    }
    CHECK(titleLeft > kDisplayMargin + kBodyFont.width);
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
    for (const Font * font : { &kTitleFont, &kBodyFont })
    {
        Canvas c;
        c.DrawChar(0, 0, 'A', *font);
        const uint8_t * g = font->Glyph('A');
        bool any          = false;
        for (int y = 0; y < font->height; ++y)
        {
            for (int x = 0; x < font->width; ++x)
            {
                bool expected = (g[y * font->BytesPerRow() + x / 8] & (0x80 >> (x % 8))) != 0;
                CHECK(c.Get(x, y) == expected);
                any = any || expected;
            }
        }
        CHECK(any);
        // characters outside printable ASCII are drawn as '?'
        CHECK(font->Glyph('\x01') == font->Glyph('?'));
        CHECK(font->Glyph(static_cast<char>(0xE4)) == font->Glyph('?'));
        CHECK(font->Glyph('A') != font->Glyph('B'));
    }
}

static void TextFitsAndIsCentred()
{
    CHECK(Canvas::TextWidth("Ready", kTitleFont) == 5 * 16);
    CHECK(Canvas::TextWidth("Scan with Matter app", kBodyFont) == 20 * 8);
    Canvas c;
    c.DrawTextCentered(0, "Ready", kTitleFont);
    int left = Canvas::kWidth, right = -1;
    for (int y = 0; y < kTitleFont.height; ++y)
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
    CHECK(std::abs(left - (Canvas::kWidth - 1 - right)) <= kTitleFont.width); // glyph padding only
}

static void NonPairingStateHasNoQr()
{
    Canvas c;
    bool called = false;
    RenderDisplayState(c, S::kReady, DisplayLines(), 25, [&](int, int) { called = true; return true; });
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
    RenderDisplayState(c, S::kPairing, DisplayLines(), size, [&](int x, int y) { return qrcodegen_getModule(qr, x, y); });
    // the title and one hint line sit above the code; the code keeps 5 px modules
    int top = kQrTopMargin + kTitleFont.height + kBodyFont.height;
    int px  = (Canvas::kHeight - top) / (size + 8);
    int x0  = (Canvas::kWidth - size * px) / 2;
    int y0  = top + 4 * px;
    CHECK(size == 21);
    CHECK(px >= 5);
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
    EveryLineFitsTheScreen();
    NetworkLinesShowNamesAndStatus();
    LongNamesAreCutToFitTheLine();
    NetworkLinesAreLeftAlignedUnderTheTitle();
    EveryStateDrawsInsideTheScreenAndLooksDifferent();
    IpLinesPreferIpv4AndNeverCutIpv6();
    NoThreadStateKeepsIpv4OnOneLineAndPutsIpv6UnderIpLabel();
    FaultScreenShowsWhyOnItsOwnLine();
    Ipv6AddressesAreRankedUniqueLocalGlobalLinkLocal();
    NonPairingStateHasNoQr();
    PairingStateDrawsQrBelowTheText();
    std::printf("%d checks, %d failures\n", sChecks, sFailures);
    return sFailures == 0 ? 0 : 1;
}
