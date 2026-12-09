/*
    AIWS Retro: a phosphor monitor look for every window. Based on KWin's colour blindness
    correction effect (Fushan Wen, GPL-2.0-or-later).
    SPDX-License-Identifier: GPL-2.0-or-later
*/
#pragma once

#include <QColor>
#include <QStringList>
#include <unordered_set>

#include "effect/offscreeneffect.h"
#include "opengl/glshadermanager.h"

namespace AiwsRetro
{

class RetroEffect : public KWin::OffscreenEffect
{
    Q_OBJECT

public:
    RetroEffect();
    ~RetroEffect() override;

    bool isActive() const override;
    bool provides(Feature) override;
    void reconfigure(ReconfigureFlags flags) override;
    int requestedEffectChainPosition() const override;
    bool drawWindow(const KWin::RenderTarget &renderTarget, const KWin::RenderViewport &viewport,
                    KWin::EffectWindow *w, int mask, const KWin::Region &logicalRegion,
                    KWin::WindowPaintData &data) override;

    static bool supported();

private Q_SLOTS:
    void slotWindowAdded(KWin::EffectWindow *w);
    void slotWindowDeleted(KWin::EffectWindow *w);

private:
    void readConfig();
    bool isAccent(KWin::EffectWindow *w) const;

    QColor m_tint;
    float m_mono = 1.0f;
    float m_scanlines = 0.18f;
    float m_scanPeriod = 3.0f;
    float m_vignette = 0.25f;
    float m_glow = 0.15f;
    QStringList m_accent;
    std::unordered_set<KWin::EffectWindow *> m_windows;
    std::unique_ptr<KWin::GLShader> m_shader;
};

} // namespace AiwsRetro
