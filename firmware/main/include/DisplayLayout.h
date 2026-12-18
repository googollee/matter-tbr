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

constexpr int kDisplayMargin  = 8;
constexpr int kHintScale      = 2;
constexpr int kHintGap        = 8; // between hint lines, and between the title and the first hint line
constexpr int kQrHintGap      = 4; // between the title and the one-line hint above the QR code

// `qrSize` is the number of modules per side (0 = no QR code available); `isBlack(x, y)` tells each module.
// With a QR code: title (scale up to 3) and one hint line at scale 1 on top, the code under them at the largest
// integer module size that still leaves a quiet zone of 4 modules around it. Without: the title and the hint
// lines (scale 2) as one block, centred vertically.
template <typename IsBlack>
void RenderDisplayState(Canvas & canvas, DisplayState state, int qrSize, IsBlack isBlack)
{
    canvas.Clear();
    const DisplayContent content = DisplayStateContent(state);
    if (DisplayStateShowsQr(state) && qrSize > 0)
    {
        int scale = Canvas::FitScale(content.title, 3);
        int y     = kDisplayMargin;
        y += canvas.DrawTextCentered(y, content.title, scale) + kQrHintGap;
        if (content.hintCount > 0)
        {
            y += canvas.DrawTextCentered(y, content.hint[0], 1);
        }
        int top = y + kDisplayMargin;
        int px  = (Canvas::kHeight - top) / (qrSize + 8);
        if (px < 1)
        {
            px = 1;
        }
        int x = (Canvas::kWidth - qrSize * px) / 2;
        canvas.DrawModules(x, top + 4 * px, qrSize, px, isBlack);
        return;
    }
    int titleScale = Canvas::FitScale(content.title, 4);
    int height     = 8 * titleScale;
    if (content.hintCount > 0)
    {
        height += kHintGap + content.hintCount * 8 * kHintScale + (content.hintCount - 1) * kHintGap;
    }
    int y = (Canvas::kHeight - height) / 2;
    y += canvas.DrawTextCentered(y, content.title, titleScale);
    for (int i = 0; i < content.hintCount; ++i)
    {
        y += kHintGap;
        y += canvas.DrawTextCentered(y, content.hint[i], kHintScale);
    }
}
