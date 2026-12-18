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

enum class DisplayState
{
    kStarting,      // "Starting": firmware initialising
    kPairing,       // "Pairing": commissioning window open, shows the pairing QR code
    kPairingWindowClosed, // "Press BOOT": not commissioned and the window timed out, a short press re-opens it
    kWifiConnecting, // "Wi-Fi...": commissioned, Wi-Fi not connected yet
    kNoNetwork,     // "Setting": no Thread network yet, the user has to create or adopt one
    kThreadAttaching, // "Thread...": Thread network exists, not attached yet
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

// What a state shows: a title in big letters and up to three hint lines under it, as in the table in docs/design.md.
// Hint lines are at most 12 characters, so they fit the screen at scale 2. The pairing state has one longer hint
// line, drawn at scale 1 above the QR code.
struct DisplayContent
{
    static constexpr int kMaxHintLines = 3;
    const char * title;
    const char * hint[kMaxHintLines];
    int hintCount;
};

inline DisplayContent DisplayStateContent(DisplayState state)
{
    switch (state)
    {
    case DisplayState::kStarting:
        return { "Starting", { "Please wait" }, 1 };
    case DisplayState::kPairing:
        return { "Pairing", { "Scan with Matter app" }, 1 };
    case DisplayState::kPairingWindowClosed:
        return { "Not paired", { "Press BOOT", "to pair" }, 2 };
    case DisplayState::kWifiConnecting:
        return { "Wi-Fi", { "Connecting", "Please wait" }, 2 };
    case DisplayState::kNoNetwork:
        return { "No Thread", { "Create one", "in Matter", "app" }, 3 };
    case DisplayState::kThreadAttaching:
        return { "Thread", { "Joining", "network..." }, 2 };
    case DisplayState::kBorderRouterNotReady:
        return { "Not ready", { "Router", "starting" }, 2 };
    case DisplayState::kReady:
        return { "Ready", { "Wi-Fi OK", "Thread OK", "Router OK" }, 3 };
    case DisplayState::kFault:
        return { "FAULT", { "Reboot, or", "hold BOOT 5s", "to reset" }, 3 };
    }
    return { "", {}, 0 };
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
