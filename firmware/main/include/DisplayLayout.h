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
 * @file DisplayLayout.h
 *
 * Lays a device state out on the canvas: a title and hint lines, plus the pairing QR code under them in the pairing
 * state. No ESP-IDF dependency, unit-tested on the host.
 *
 **/

#pragma once

#include "Canvas.h"
#include "DisplayState.h"

constexpr int kDisplayMargin = 8;
constexpr int kQrTopMargin   = 4;  // above the title when a QR code is shown, to leave room for the code
constexpr int kTitleGap      = 16; // between the title and the Wi-Fi line
constexpr int kLineGap       = 8;  // between the left-aligned lines

// `qrSize` is the number of modules per side (0 = no QR code available); `isBlack(x, y)` tells each module.
// Pairing (QR code): the title and one hint line on top, centred, the code under them at the largest integer module
// size that still leaves a quiet zone of 4 modules around it (the quiet zone is also the gap to the hint line).
// Every other state: the centred title and the left-aligned lines (Wi-Fi, IP, Thread, description; the IP address
// takes a second line when it has to, and lines that are empty are left out), as one block centred vertically.
template <typename IsBlack>
void RenderDisplayState(Canvas & canvas, DisplayState state, const DisplayLines & lines, int qrSize, IsBlack isBlack)
{
    canvas.Clear();
    const DisplayContent content = DisplayStateContent(state);
    if (DisplayStateShowsQr(state) && qrSize > 0)
    {
        int y = kQrTopMargin;
        y += canvas.DrawTextCentered(y, content.title, kTitleFont);
        y += canvas.DrawTextCentered(y, content.hint, kBodyFont);
        int px = (Canvas::kHeight - y) / (qrSize + 8);
        if (px < 1)
        {
            px = 1;
        }
        int x = (Canvas::kWidth - qrSize * px) / 2;
        canvas.DrawModules(x, y + 4 * px, qrSize, px, isBlack);
        return;
    }
    const char * const body[] = { lines.wifi, lines.ipLabel, lines.ip, lines.ip2, lines.thread, content.hint, content.hint2, lines.fault };
    int count                 = 0;
    for (const char * line : body)
    {
        count += line[0] != '\0' ? 1 : 0;
    }
    const int height = kTitleFont.height + kTitleGap + count * kBodyFont.height + (count - 1) * kLineGap;
    int y            = (Canvas::kHeight - height) / 2;
    y += canvas.DrawTextCentered(y, content.title, kTitleFont) + kTitleGap;
    for (const char * line : body)
    {
        if (line[0] != '\0')
        {
            y += canvas.DrawText(kDisplayMargin, y, line, kBodyFont) + kLineGap;
        }
    }
}
