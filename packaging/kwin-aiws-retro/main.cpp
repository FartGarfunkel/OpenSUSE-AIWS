/*
    SPDX-License-Identifier: GPL-2.0-or-later
*/
#include "retro.h"

namespace AiwsRetro
{
KWIN_EFFECT_FACTORY_SUPPORTED(RetroEffect, "metadata.json", return RetroEffect::supported();)
} // namespace AiwsRetro

#include "main.moc"
