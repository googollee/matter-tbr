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
 * @file DisplayState.h
 *
 * The nine device states shown on the e-paper screen, their titles and hint lines, and how a snapshot of the
 * device is resolved into one of them. No ESP-IDF or Matter dependency, so it can be unit-tested on the
 * host (see firmware/test, `make fw-test`). The mapping to user actions is in docs/design.md.
 *
 **/

#pragma once

#include <cstddef>
#include <cstdint>
#include <cstring>

enum class DisplayState
{
    kStarting,      // "Starting": firmware initialising
    kPairing,       // "Pairing": commissioning window open, shows the pairing QR code
    kPairingWindowClosed, // "Not paired": not commissioned and the window timed out, a short press re-opens it
    kWifiConnecting, // "Wi-Fi": commissioned, Wi-Fi not connected yet
    kNoNetwork,     // "No Thread": no Thread network yet, the user has to add the border router in HA
    kThreadAttaching, // "Thread": Thread network exists, not attached yet
    kBorderRouterNotReady, // "Not ready": attached, border router not up yet
    kReady,         // "Ready": everything works
    kFault,         // "FAULT": unrecoverable error
};

// Why the device is in the FAULT state, shown on the screen as "Error: <text>".
enum class FaultCode
{
    kNone,
    kNvs,          // nvs_flash_init failed
    kEventLoop,    // the default event loop could not be created
    kWifi,         // the Wi-Fi stack could not be initialised
    kWebServer,    // the border router web server (REST API) did not start
    kMatterInit,   // the Matter device manager failed to initialise
    kServerStart,  // the Matter server start-up could not be scheduled
    kThreadBrMgmt, // the Thread border router management cluster failed to initialise
    kBorderRouter, // the border router failed to initialise
    kQrCode,       // the pairing QR code could not be made
};

inline const char * FaultCodeText(FaultCode code)
{
    switch (code)
    {
    case FaultCode::kNone:
        return "";
    case FaultCode::kNvs:
        return "NVS";
    case FaultCode::kEventLoop:
        return "EVENT LOOP";
    case FaultCode::kWifi:
        return "WIFI";
    case FaultCode::kWebServer:
        return "WEB SERVER";
    case FaultCode::kMatterInit:
        return "MATTER INIT";
    case FaultCode::kServerStart:
        return "SERVER START";
    case FaultCode::kThreadBrMgmt:
        return "TBR MGMT";
    case FaultCode::kBorderRouter:
        return "BORDER ROUTER";
    case FaultCode::kQrCode:
        return "QR CODE";
    }
    return "";
}

// What the device reports. Filled in by Display.cpp, read from the Matter and OpenThread stacks.
struct DeviceSnapshot
{
    bool fault                = false; // an unrecoverable error was reported
    FaultCode faultCode       = FaultCode::kNone; // why, the first one reported
    bool serverReady          = false; // the Matter server finished initialising
    bool commissioned         = false; // at least one fabric exists
    bool commissioningWindowOpen = false;
    bool wifiConnected        = false;
    bool threadDatasetPresent = false; // an active Thread dataset exists
    bool threadAttached       = false; // role is child, router or leader
    bool borderRouterReady    = false; // the border router service is initialised
    char wifiName[33]         = {};    // SSID of the connected Wi-Fi network, empty if unknown
    char threadName[17]       = {};    // name of the active Thread network, empty if unknown
    char ipv4[16]             = {};    // address of the Wi-Fi interface, empty if none
    char ipv6[46]             = {};    // the IPv6 address to show (see Ipv6DisplayRank), empty if none
};

// Checks in the order of the table in docs/design.md; the first state that does not hold decides.
inline DisplayState ResolveDisplayState(const DeviceSnapshot & s)
{
    if (s.fault)
    {
        return DisplayState::kFault;
    }
    if (!s.serverReady)
    {
        return DisplayState::kStarting;
    }
    if (s.commissioningWindowOpen)
    {
        return DisplayState::kPairing;
    }
    if (!s.commissioned)
    {
        return DisplayState::kPairingWindowClosed;
    }
    if (!s.wifiConnected)
    {
        return DisplayState::kWifiConnecting;
    }
    if (!s.threadDatasetPresent)
    {
        return DisplayState::kNoNetwork;
    }
    if (!s.threadAttached)
    {
        return DisplayState::kThreadAttaching;
    }
    if (!s.borderRouterReady)
    {
        return DisplayState::kBorderRouterNotReady;
    }
    return DisplayState::kReady;
}

// What a state shows: a title in big letters and a description of one line, or two (`hint2`) under it, as in the table in docs/design.md.
// The Wi-Fi and Thread lines come from FormatNetworkLines. Titles are at most 12 characters (16 px each) and the
// other lines at most 23 (8 px each), so both fit the 200 px width.
struct DisplayContent
{
    const char * title;
    const char * hint;
    const char * hint2 = ""; // second description line, empty if the description fits one line
};

constexpr int kMaxLineChars = 23;

inline DisplayContent DisplayStateContent(DisplayState state)
{
    switch (state)
    {
    case DisplayState::kStarting:
        return { "Starting", "Please wait" };
    case DisplayState::kPairing:
        return { "Pairing", "Scan with HA app" };
    case DisplayState::kPairingWindowClosed:
        return { "Not paired", "Press BOOT to pair" };
    case DisplayState::kWifiConnecting:
        return { "Wi-Fi", "Please wait" };
    case DisplayState::kNoNetwork:
        return { "No Thread", "Add OTBR(http://IP)", "in HA" };
    case DisplayState::kThreadAttaching:
        return { "Thread", "Joining network..." };
    case DisplayState::kBorderRouterNotReady:
        return { "Not ready", "Router starting" };
    case DisplayState::kReady:
        return { "Ready", "All OK" };
    case DisplayState::kFault:
        return { "FAULT", "Reboot, or hold BOOT 5s" };
    }
    return { "", "" };
}

// The network lines under the title: "WiFi: <name>", the IP address and "Thread: <name>". `ip2` is only used
// for an IPv6 address that does not fit one line. `ipLabel` ("IP:" on a line of its own above an IPv6 address) and
// `thread` and `fault` ("Error: <why>", only in the FAULT state) are empty when the line is not shown.
struct DisplayLines
{
    char wifi[kMaxLineChars + 1]    = {};
    char ipLabel[kMaxLineChars + 1] = {};
    char ip[kMaxLineChars + 1]      = {};
    char ip2[kMaxLineChars + 1]     = {};
    char thread[kMaxLineChars + 1]  = {};
    char fault[kMaxLineChars + 1]   = {};

    bool operator==(const DisplayLines & o) const
    {
        return std::strcmp(wifi, o.wifi) == 0 && std::strcmp(ipLabel, o.ipLabel) == 0 && std::strcmp(ip, o.ip) == 0 &&
            std::strcmp(ip2, o.ip2) == 0 && std::strcmp(thread, o.thread) == 0 && std::strcmp(fault, o.fault) == 0;
    }
    bool operator!=(const DisplayLines & o) const { return !(*this == o); }
};

// Writes `label` and `value` into out, cutting the value to fit kMaxLineChars: a value that is too long keeps its
// start and ends in "..".
inline void FormatLine(char * out, const char * label, const char * value)
{
    const size_t labelLen = std::strlen(label);
    const size_t room     = kMaxLineChars - labelLen;
    std::memcpy(out, label, labelLen);
    size_t len = std::strlen(value);
    if (len <= room)
    {
        std::memcpy(out + labelLen, value, len);
    }
    else
    {
        std::memcpy(out + labelLen, value, room - 2);
        out[labelLen + room - 2] = '.';
        out[labelLen + room - 1] = '.';
        len                      = room;
    }
    out[labelLen + len] = '\0';
}

// Which IPv6 addresses are shown, by the first two bytes: unique local (fc00::/7) is preferred over global
// (2000::/3), and that over link-local (fe80::/10); everything else is not shown (rank 0).
inline int Ipv6DisplayRank(uint8_t firstByte, uint8_t secondByte)
{
    if ((firstByte & 0xFE) == 0xFC)
    {
        return 3;
    }
    if ((firstByte & 0xE0) == 0x20)
    {
        return 2;
    }
    return firstByte == 0xFE && (secondByte & 0xC0) == 0x80 ? 1 : 0;
}

// "IP: <IPv4>" if there is one. Otherwise the IPv6 address without a label, never cut: one that is longer than a
// line is broken after a colon into two. "IP: --" with neither.
inline void FormatIpLines(DisplayLines & lines, const char * ipv4, const char * ipv6)
{
    const size_t len = std::strlen(ipv6);
    if (ipv4[0] != '\0' || len == 0)
    {
        FormatLine(lines.ip, "IP: ", ipv4[0] != '\0' ? ipv4 : "--");
        return;
    }
    if (len <= kMaxLineChars)
    {
        std::memcpy(lines.ip, ipv6, len + 1);
        return;
    }
    size_t split = kMaxLineChars; // length of the first line
    while (split > 1 && ipv6[split - 1] != ':')
    {
        --split;
    }
    std::memcpy(lines.ip, ipv6, split);
    lines.ip[split] = '\0';
    FormatLine(lines.ip2, "", ipv6 + split);
}

// Wi-Fi: the SSID once connected, "Connecting" while the state is "Wi-Fi connecting", otherwise "--".
// Thread: the network name once there is a Thread network, no line at all in the "no Thread network" state, otherwise
// "--". In that state an IPv6 address gets "IP:" on a line of its own, so the address keeps both lines.
inline DisplayLines FormatNetworkLines(DisplayState state, const DeviceSnapshot & s)
{
    DisplayLines lines;
    const char * wifi = "--";
    if (s.wifiConnected)
    {
        wifi = s.wifiName[0] != '\0' ? s.wifiName : "Connected";
    }
    else if (state == DisplayState::kWifiConnecting)
    {
        wifi = "Connecting";
    }
    FormatLine(lines.wifi, "WiFi: ", wifi);
    if (state != DisplayState::kNoNetwork)
    {
        const char * thread = s.threadDatasetPresent && s.threadName[0] != '\0' ? s.threadName : "--";
        FormatLine(lines.thread, "Thread: ", thread);
    }
    FormatIpLines(lines, s.ipv4, s.ipv6);
    if (state == DisplayState::kNoNetwork && s.ipv4[0] == '\0' && s.ipv6[0] != '\0')
    {
        std::strcpy(lines.ipLabel, "IP:");
    }
    if (state == DisplayState::kFault && s.faultCode != FaultCode::kNone)
    {
        FormatLine(lines.fault, "Error: ", FaultCodeText(s.faultCode));
    }
    return lines;
}

inline const char * DisplayStateText(DisplayState state)
{
    return DisplayStateContent(state).title;
}

// Only the pairing state shows the QR code under the text.
inline bool DisplayStateShowsQr(DisplayState state)
{
    return state == DisplayState::kPairing;
}
