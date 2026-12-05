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
 * @file Canvas.h
 *
 * A 200x200, 1 bit per pixel frame buffer for the e-paper screen: row by row, 8 pixels per byte with the most
 * significant bit first, 1 = black. Text uses the built-in 8x8 ASCII font scaled by an integer factor. No ESP-IDF
 * dependency, unit-tested on the host.
 *
 **/

#pragma once

#include <cstdint>
#include <cstring>

#include "font8x8_basic.h"

class Canvas
{
public:
    static constexpr int kWidth  = 200;
    static constexpr int kHeight = 200;
    static constexpr int kBytes  = kWidth * kHeight / 8;

    Canvas() { Clear(); }

    void Clear() { std::memset(mBits, 0, sizeof(mBits)); }

    const uint8_t * Data() const { return mBits; }

    bool Get(int x, int y) const
    {
        if (x < 0 || y < 0 || x >= kWidth || y >= kHeight)
        {
            return false;
        }
        return (mBits[(y * kWidth + x) / 8] & (0x80 >> (x % 8))) != 0;
    }

    void Set(int x, int y, bool black)
    {
        if (x < 0 || y < 0 || x >= kWidth || y >= kHeight)
        {
            return;
        }
        uint8_t & b = mBits[(y * kWidth + x) / 8];
        uint8_t m   = 0x80 >> (x % 8);
        b           = black ? (b | m) : (b & ~m);
    }

    void FillRect(int x, int y, int w, int h, bool black)
    {
        for (int j = 0; j < h; ++j)
        {
            for (int i = 0; i < w; ++i)
            {
                Set(x + i, y + j, black);
            }
        }
    }

    // Draws one ASCII character (anything else becomes '?') with its top-left corner at (x, y).
    void DrawChar(int x, int y, char c, int scale)
    {
        unsigned char u = static_cast<unsigned char>(c);
        if (u >= 128)
        {
            u = '?';
        }
        for (int row = 0; row < 8; ++row)
        {
            for (int col = 0; col < 8; ++col)
            {
                if (font8x8_basic[u][row] & (1 << col)) // bit 0 is the leftmost pixel
                {
                    FillRect(x + col * scale, y + row * scale, scale, scale, true);
                }
            }
        }
    }

    // The largest scale (at most maxScale) at which `text` fits the screen width.
    static int FitScale(const char * text, int maxScale)
    {
        int len = static_cast<int>(std::strlen(text));
        if (len == 0)
        {
            return maxScale;
        }
        int scale = kWidth / (len * 8);
        if (scale > maxScale)
        {
            scale = maxScale;
        }
        return scale < 1 ? 1 : scale;
    }

    // Draws `text` horizontally centred, top edge at y. Returns the height used.
    int DrawTextCentered(int y, const char * text, int scale)
    {
        int len = static_cast<int>(std::strlen(text));
        int x   = (kWidth - len * 8 * scale) / 2;
        for (int i = 0; i < len; ++i)
        {
            DrawChar(x + i * 8 * scale, y, text[i], scale);
        }
        return 8 * scale;
    }

    // Draws a QR code of `size` modules (isBlack(x, y) tells each module), each module `px` pixels, with the
    // top-left corner of the code at (x, y). The quiet zone is the caller's business (the canvas starts white).
    template <typename IsBlack>
    void DrawModules(int x, int y, int size, int px, IsBlack isBlack)
    {
        for (int j = 0; j < size; ++j)
        {
            for (int i = 0; i < size; ++i)
            {
                if (isBlack(i, j))
                {
                    FillRect(x + i * px, y + j * px, px, px, true);
                }
            }
        }
    }

private:
    uint8_t mBits[kBytes];
};
