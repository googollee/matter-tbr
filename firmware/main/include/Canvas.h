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
 * significant bit first, 1 = black. Text uses the built-in ASCII bitmap fonts (FontData.h): a 16x32 bold one for titles
 * and an 8x16 one for hint lines. No ESP-IDF dependency, unit-tested on the host.
 *
 **/

#pragma once

#include <cstdint>
#include <cstring>

#include "FontData.h"

// A fixed-size bitmap font covering ASCII 0x20-0x7E: `height` rows per glyph, ceil(width / 8) bytes per row,
// most significant bit = leftmost pixel.
struct Font
{
    int width;
    int height;
    const uint8_t * glyphs;

    // Anything outside the printable ASCII range is drawn as '?'.
    const uint8_t * Glyph(char c) const
    {
        unsigned char u = static_cast<unsigned char>(c);
        if (u < 0x20 || u > 0x7E)
        {
            u = '?';
        }
        return glyphs + (u - 0x20) * BytesPerRow() * height;
    }

    int BytesPerRow() const { return (width + 7) / 8; }
};

constexpr Font kTitleFont{ kTitleWidth, kTitleHeight, kTitleGlyphs };
constexpr Font kBodyFont{ kBodyWidth, kBodyHeight, kBodyGlyphs };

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

    // Draws one character with its top-left corner at (x, y).
    void DrawChar(int x, int y, char c, const Font & font)
    {
        const uint8_t * g = font.Glyph(c);
        const int bpr     = font.BytesPerRow();
        for (int row = 0; row < font.height; ++row)
        {
            for (int col = 0; col < font.width; ++col)
            {
                if (g[row * bpr + col / 8] & (0x80 >> (col % 8)))
                {
                    Set(x + col, y + row, true);
                }
            }
        }
    }

    static int TextWidth(const char * text, const Font & font) { return static_cast<int>(std::strlen(text)) * font.width; }

    // Draws `text` with its top-left corner at (x, y). Returns the height used.
    int DrawText(int x, int y, const char * text, const Font & font)
    {
        for (int i = 0; text[i] != '\0'; ++i)
        {
            DrawChar(x + i * font.width, y, text[i], font);
        }
        return font.height;
    }

    // Draws `text` horizontally centred, top edge at y. Returns the height used.
    int DrawTextCentered(int y, const char * text, const Font & font)
    {
        int len = static_cast<int>(std::strlen(text));
        int x   = (kWidth - TextWidth(text, font)) / 2;
        for (int i = 0; i < len; ++i)
        {
            DrawChar(x + i * font.width, y, text[i], font);
        }
        return font.height;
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
