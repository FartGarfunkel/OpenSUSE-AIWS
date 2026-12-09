/*
    AIWS Retro: a phosphor monitor look for every window. Based on KWin's colour blindness
    correction effect (Fushan Wen, GPL-2.0-or-later).
    SPDX-License-Identifier: GPL-2.0-or-later
*/
#include "retro.h"

#include "core/rendertarget.h"
#include "core/renderviewport.h"
#include "effect/effecthandler.h"
#include "opengl/glshader.h"
#include "retroconfig.h"

#include <QLoggingCategory>

Q_LOGGING_CATEGORY(AIWS_RETRO, "kwin_effect_aiws_retro", QtWarningMsg)

static void ensureResources()
{
    Q_INIT_RESOURCE(retro);
}

namespace AiwsRetro
{
using namespace KWin;

RetroEffect::RetroEffect()
{
    ensureResources();
    RetroConfig::instance(effects->config());
    readConfig();
    m_shader = ShaderManager::instance()->generateShaderFromFile(ShaderTrait::MapTexture, QString(),
                                                                 QStringLiteral(":/effects/aiws_retro/shaders/retro.frag"));
    if (!m_shader) {
        qCCritical(AIWS_RETRO) << "AIWS Retro: the shader did not compile; the effect stays off";
        return;
    }
    for (EffectWindow *w : effects->stackingOrder()) {
        slotWindowAdded(w);
    }
    connect(effects, &EffectsHandler::windowAdded, this, &RetroEffect::slotWindowAdded);
    connect(effects, &EffectsHandler::windowDeleted, this, &RetroEffect::slotWindowDeleted);
    effects->addRepaintFull();
}

RetroEffect::~RetroEffect() = default;

bool RetroEffect::supported()
{
    return effects->isOpenGLCompositing();
}

void RetroEffect::readConfig()
{
    RetroConfig::self()->read();
    m_tint = RetroConfig::tint();
    m_mono = std::clamp<float>(RetroConfig::mono(), 0.0f, 1.0f);
    m_scanlines = std::clamp<float>(RetroConfig::scanlines(), 0.0f, 1.0f);
    m_scanPeriod = std::clamp<float>(RetroConfig::scanlinePeriod(), 1.0f, 16.0f);
    m_vignette = std::clamp<float>(RetroConfig::vignette(), 0.0f, 1.0f);
    m_glow = std::clamp<float>(RetroConfig::glow(), 0.0f, 1.0f);
    m_accent = RetroConfig::accentClasses();
}

bool RetroEffect::isAccent(EffectWindow *w) const
{
    const QString cls = w->windowClass();
    for (const QString &a : m_accent) {
        if (!a.isEmpty() && cls.contains(a, Qt::CaseInsensitive)) {
            return true;
        }
    }
    return false;
}

void RetroEffect::slotWindowAdded(EffectWindow *w)
{
    if (!m_shader || m_windows.contains(w)) {
        return;
    }
    redirect(w);
    setShader(w, m_shader.get());
    m_windows.insert(w);
}

void RetroEffect::slotWindowDeleted(EffectWindow *w)
{
    m_windows.erase(w);
}

bool RetroEffect::drawWindow(const RenderTarget &renderTarget, const RenderViewport &viewport, EffectWindow *w,
                             int mask, const Region &logicalRegion, WindowPaintData &data)
{
    if (m_shader) {
        // the uniforms stay in the program; OffscreenEffect binds it again and adds its own
        ShaderBinder binder(m_shader.get());
        m_shader->setUniform("tint", QVector3D(m_tint.redF(), m_tint.greenF(), m_tint.blueF()));
        m_shader->setUniform("mono", isAccent(w) ? 0.0f : m_mono);
        m_shader->setUniform("scanlines", m_scanlines);
        m_shader->setUniform("scanPeriod", float(m_scanPeriod * viewport.scale()));
        m_shader->setUniform("vignette", m_vignette);
        m_shader->setUniform("glow", m_glow);
        const QSize size = renderTarget.size();
        m_shader->setUniform("screenSize", QVector2D(size.width(), size.height()));
        const QSizeF ws = w->expandedGeometry().size() * viewport.scale();
        m_shader->setUniform("texelSize", QVector2D(1.0 / std::max(1.0, ws.width()), 1.0 / std::max(1.0, ws.height())));
    }
    return OffscreenEffect::drawWindow(renderTarget, viewport, w, mask, logicalRegion, data);
}

bool RetroEffect::isActive() const
{
    return !m_windows.empty();
}

bool RetroEffect::provides(Feature f)
{
    return f == Contrast;
}

void RetroEffect::reconfigure(ReconfigureFlags)
{
    readConfig();       // all of it is uniforms: no re-redirecting needed
    effects->addRepaintFull();
}

int RetroEffect::requestedEffectChainPosition() const
{
    return 99;          // after everything else: the whole picture goes through the phosphor
}

} // namespace AiwsRetro

#include "moc_retro.cpp"
