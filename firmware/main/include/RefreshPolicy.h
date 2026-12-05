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
 * @file RefreshPolicy.h
 *
 * Decides between partial and full refresh: the first refresh after power-up is a full one, and so is the next
 * refresh once 10 minutes have passed since the last full refresh. No ESP-IDF dependency, unit-tested on the host.
 *
 **/

#pragma once

#include <cstdint>

enum class RefreshMode
{
    kPartial,
    kFull,
};

class RefreshPolicy
{
public:
    static constexpr uint64_t kFullRefreshIntervalMs = 10ull * 60 * 1000;

    // Mode for a refresh happening at `nowMs` (monotonic milliseconds). Call MarkRefreshed afterwards.
    RefreshMode NextMode(uint64_t nowMs) const
    {
        if (!mHasFullRefresh || nowMs - mLastFullMs >= kFullRefreshIntervalMs)
        {
            return RefreshMode::kFull;
        }
        return RefreshMode::kPartial;
    }

    void MarkRefreshed(RefreshMode mode, uint64_t nowMs)
    {
        if (mode == RefreshMode::kFull)
        {
            mHasFullRefresh = true;
            mLastFullMs     = nowMs;
        }
    }

private:
    bool mHasFullRefresh  = false;
    uint64_t mLastFullMs  = 0;
};
