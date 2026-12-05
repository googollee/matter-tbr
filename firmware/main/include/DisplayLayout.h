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
 * Lays a device state out on the canvas: one line of text, plus the pairing QR code under it in the pairing
 * state. No ESP-IDF dependency, unit-tested on the host.
 *
 **/

#pragma once

#include "Canvas.h"
#include "DisplayState.h"

constexpr int kDisplayMargin = 8;

// `qrSize` is the number of modules per side (0 = no QR code available); `isBlack(x, y)` tells each module.
// The QR code gets the largest integer module size that still leaves a quiet zone of 4 modules around it.
template <typename IsBlack>
void RenderDisplayState(Canvas & canvas, DisplayState state, int qrSize, IsBlack isBlack)
{
    canvas.Clear();
    const char * text = DisplayStateText(state);
    if (DisplayStateShowsQr(state) && qrSize > 0)
    {
        int scale  = Canvas::FitScale(text, 3);
        int top    = kDisplayMargin + canvas.DrawTextCentered(kDisplayMargin, text, scale) + kDisplayMargin;
        int px     = (Canvas::kHeight - top) / (qrSize + 8);
        if (px < 1)
        {
            px = 1;
        }
        int x = (Canvas::kWidth - qrSize * px) / 2;
        int y = top + 4 * px;
        canvas.DrawModules(x, y, qrSize, px, isBlack);
        return;
    }
    int scale = Canvas::FitScale(text, 4);
    canvas.DrawTextCentered((Canvas::kHeight - 8 * scale) / 2, text, scale);
}
