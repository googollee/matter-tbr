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
 * The eight device states shown on the e-paper screen, their titles and hint lines, and how a snapshot of the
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

// What the device reports. Filled in by Display.cpp, read from the Matter and OpenThread stacks.
struct DeviceSnapshot
{
    bool fault                = false; // an unrecoverable error was reported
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

// What a state shows: a title in big letters and one description line under it, as in the table in docs/design.md.
// The Wi-Fi and Thread lines come from FormatNetworkLines. Titles are at most 12 characters (16 px each) and the
// other lines at most 23 (8 px each), so both fit the 200 px width.
struct DisplayContent
{
    const char * title;
    const char * hint;
};

constexpr int kMaxLineChars = 23;

inline DisplayContent DisplayStateContent(DisplayState state)
{
    switch (state)
    {
    case DisplayState::kStarting:
        return { "Starting", "Please wait" };
    case DisplayState::kPairing:
        return { "Pairing", "Scan with Matter app" };
    case DisplayState::kPairingWindowClosed:
        return { "Not paired", "Press BOOT to pair" };
    case DisplayState::kWifiConnecting:
        return { "Wi-Fi", "Please wait" };
    case DisplayState::kNoNetwork:
        return { "No Thread", "Add OTBR in HA" };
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
// for an IPv6 address that does not fit one line.
struct DisplayLines
{
    char wifi[kMaxLineChars + 1]   = {};
    char ip[kMaxLineChars + 1]     = {};
    char ip2[kMaxLineChars + 1]    = {};
    char thread[kMaxLineChars + 1] = {};

    bool operator==(const DisplayLines & o) const
    {
        return std::strcmp(wifi, o.wifi) == 0 && std::strcmp(ip, o.ip) == 0 && std::strcmp(ip2, o.ip2) == 0 &&
            std::strcmp(thread, o.thread) == 0;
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

// Which IPv6 addresses can be typed into HA, by the first byte: unique local (fc00::/7) is preferred over global
// (2000::/3); everything else, link-local included, is not shown (rank 0).
inline int Ipv6DisplayRank(uint8_t firstByte)
{
    if ((firstByte & 0xFE) == 0xFC)
    {
        return 2;
    }
    return (firstByte & 0xE0) == 0x20 ? 1 : 0;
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
// Thread: the network name once there is a Thread network, "None" in the "no Thread network" state, otherwise "--".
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
    const char * thread = "--";
    if (s.threadDatasetPresent)
    {
        thread = s.threadName[0] != '\0' ? s.threadName : "--";
    }
    else if (state == DisplayState::kNoNetwork)
    {
        thread = "None";
    }
    FormatLine(lines.wifi, "WiFi: ", wifi);
    FormatLine(lines.thread, "Thread: ", thread);
    FormatIpLines(lines, s.ipv4, s.ipv6);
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
