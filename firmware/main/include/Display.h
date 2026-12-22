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
 * @file Display.h
 *
 * Status display on the 1.54" e-paper plug-in board (SSD1681 over SPI, driven by esp_lcd_ssd1681). A task polls
 * the device state once a second and redraws the screen when the state changes; see docs/design.md.
 *
 **/

#pragma once

#include "DisplayState.h"

/** Starts the display task. Does nothing when CONFIG_EPAPER_DISPLAY is off. */
void InitDisplay();

/** The Matter server finished initialising (leaves "Starting"). */
void DisplaySetServerReady();

/** The OpenThread border router service has been initialised. */
void DisplaySetBorderRouterReady();

/** An unrecoverable error happened; the screen shows FAULT from now on. */
// Enters the FAULT state. The first `why` reported stays on the screen.
void DisplaySetFault(FaultCode why);
