/*
    AIWS Retro: the CRT (see retro.h). The offscreen pattern follows KWin's zoom
    effect (GPL-2.0-or-later).
    SPDX-License-Identifier: GPL-2.0-or-later
*/
#include "retro.h"

#include "core/region.h"
#include "core/rendertarget.h"
#include "core/renderviewport.h"
#include "effect/effecthandler.h"
#include "opengl/glutils.h"
#include "retroconfig.h"
#include "wayland/surface.h"

#include <QDir>
#include <QFile>
#include <QLoggingCategory>
#include <QVector4D>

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
    connect(effects, &EffectsHandler::screenRemoved, this, &RetroEffect::slotScreenRemoved);
    effects->addRepaintFull();
}

RetroEffect::~RetroEffect() = default;

std::unique_ptr<GLShader> RetroEffect::loadShader(const QString &name) const
{
    // development (kwinrc ShaderDir): a shader from that folder, the built-in one if it
    // is missing there or does not compile
    if (!m_shaderDir.isEmpty()) {
        const QString path = QDir(m_shaderDir).filePath(name);
        if (QFile::exists(path)) {
            if (auto s = ShaderManager::instance()->generateShaderFromFile(ShaderTrait::MapTexture, QString(), path)) {
                return s;
            }
            qCWarning(AIWS_RETRO) << "AIWS Retro:" << path << "did not compile; using the built-in shader";
        }
    }
    return ShaderManager::instance()->generateShaderFromFile(ShaderTrait::MapTexture, QString(),
                                                             QStringLiteral(":/effects/aiws_retro/shaders/") + name);
}

void RetroEffect::dropShaders()
{
    // read again at the next frame (a changed ShaderDir, or its files)
    effects->makeOpenGLContextCurrent();
    m_shader.reset();
    m_maskShader.reset();
    m_morphShader.reset();
    m_holdShader.reset();
    m_winShader.reset();
}

bool RetroEffect::buildWindowLight(Offscreen *off, const QList<QVector4D> &rects)
{
    // one texel per window rect: how light that window is on the whole (from the mask's
    // lightness), so e-paper turns light apps dark but never a white card in a dark app
    if (!m_winShader) {
        m_winShader = loadShader(QStringLiteral("winlight.frag"));
    }
    if (!m_winShader || !off->mask[0]) {
        return false;
    }
    const QSize size(32, 1);
    if (!off->win) {
        off->win = GLTexture::allocate(GL_RGBA8, size);
        if (!off->win) {
            return false;
        }
        off->win->setFilter(GL_NEAREST);
        off->win->setWrapMode(GL_CLAMP_TO_EDGE);
        off->winFbo = std::make_unique<GLFramebuffer>(off->win.get());
    }
    QMatrix4x4 projection;
    projection.ortho(QRectF(0, 0, size.width(), size.height()));
    GLFramebuffer::pushFramebuffer(off->winFbo.get());
    ShaderManager::instance()->pushShader(m_winShader.get());
    m_winShader->setUniform(GLShader::Mat4Uniform::ModelViewProjectionMatrix, projection);
    m_winShader->setUniform("sceneSize", QVector2D(off->texture->width(), off->texture->height()));
    m_winShader->setUniform("count", int(std::min<qsizetype>(rects.size(), 32)));
    m_winShader->setUniform("flipY", m_maskFlipY ? 1 : 0);
    for (int i = 0; i < rects.size() && i < 32; ++i) {
        m_winShader->setUniform(QStringLiteral("rects[%1]").arg(i).toLatin1().constData(), rects[i]);
    }
    off->mask[0]->render(QSizeF(size));
    ShaderManager::instance()->popShader();
    GLFramebuffer::popFramebuffer();
    return true;
}

bool RetroEffect::buildPictureMask(Offscreen *off, const QList<QVector4D> &webRects)
{
    if (!m_maskShader) {
        m_maskShader = loadShader(QStringLiteral("mask.frag"));
        m_morphShader = loadShader(QStringLiteral("morph.frag"));
        m_holdShader = loadShader(QStringLiteral("hold.frag"));
    }
    if (!m_maskShader || !m_morphShader || !m_holdShader) {
        return false;
    }
    const QSize size((off->texture->width() + 7) / 8, (off->texture->height() + 7) / 8);
    for (int i = 0; i < 2; ++i) {
        if (!off->mask[i] || off->mask[i]->size() != size) {
            off->mask[i] = GLTexture::allocate(GL_RGBA8, size);
            if (!off->mask[i]) {
                return false;
            }
            off->mask[i]->setFilter(GL_LINEAR);
            off->mask[i]->setWrapMode(GL_CLAMP_TO_EDGE);
            off->maskFbo[i] = std::make_unique<GLFramebuffer>(off->mask[i].get());
        }
        if (!off->shown[i] || off->shown[i]->size() != size) {
            off->shown[i] = GLTexture::allocate(GL_RGBA8, size);
            if (!off->shown[i]) {
                return false;
            }
            off->shown[i]->setFilter(GL_LINEAR);
            off->shown[i]->setWrapMode(GL_CLAMP_TO_EDGE);
            off->shownFbo[i] = std::make_unique<GLFramebuffer>(off->shown[i].get());
            GLFramebuffer::pushFramebuffer(off->shownFbo[i].get());
            glClearColor(0, 0, 0, 0);
            glClear(GL_COLOR_BUFFER_BIT);
            GLFramebuffer::popFramebuffer();
        }
    }
    QMatrix4x4 projection;
    projection.ortho(QRectF(0, 0, size.width(), size.height()));
    const QVector2D maskSize(size.width(), size.height());

    // 1. how textured and coloured each block is (the screen -> mask 0)
    GLFramebuffer::pushFramebuffer(off->maskFbo[0].get());
    ShaderManager::instance()->pushShader(m_maskShader.get());
    m_maskShader->setUniform(GLShader::Mat4Uniform::ModelViewProjectionMatrix, projection);
    m_maskShader->setUniform("sceneSize", QVector2D(off->texture->width(), off->texture->height()));
    m_maskShader->setUniform("maskSize", maskSize);
    {
        // the phosphor's hue in the chroma plane: its own text and lines are never a picture
        const QVector2D ch(m_tint.redF() - m_tint.greenF(), 0.5 * (m_tint.redF() + m_tint.greenF()) - m_tint.blueF());
        m_maskShader->setUniform("tintDir", ch.length() > 0.05f ? ch.normalized() : QVector2D());
    }
    m_maskShader->setUniform("webCount", int(std::min<qsizetype>(webRects.size(), 16)));
    for (int i = 0; i < webRects.size() && i < 16; ++i) {
        m_maskShader->setUniform(QStringLiteral("webRects[%1]").arg(i).toLatin1().constData(), webRects[i]);
    }
    m_maskShader->setUniform("flipY", m_maskFlipY ? 1 : 0);
    off->texture->render(QSizeF(size));
    ShaderManager::instance()->popShader();
    GLFramebuffer::popFramebuffer();

    // 2. clean up, each along x, then y, ping-ponging between the two masks: shrink 2,
    //    grow 2 (drops icons, logos, buttons); then each picture fills its rectangle up to
    //    the page around it (twice: rows, columns, rows, columns), and one block more, so
    //    its edges are picture to the last pixel (the page in those blocks is dark and
    //    looks the same either way)
    struct Pass { int radius; int grow; };
    const Pass passes[] = {{2, 0}, {2, 1}, {m_fillReach, 3}, {m_fillReach, 3}, {1, 1}};
    ShaderManager::instance()->pushShader(m_morphShader.get());
    m_morphShader->setUniform(GLShader::Mat4Uniform::ModelViewProjectionMatrix, projection);
    m_morphShader->setUniform("maskSize", maskSize);
    for (const Pass &p : passes) {
        m_morphShader->setUniform("radius", p.radius);
        m_morphShader->setUniform("grow", p.grow);
        for (int axis = 0; axis < 2; ++axis) {
            const int from = axis == 0 ? 0 : 1;
            m_morphShader->setUniform("dir", axis == 0 ? QVector2D(1, 0) : QVector2D(0, 1));
            GLFramebuffer::pushFramebuffer(off->maskFbo[1 - from].get());
            off->mask[from]->render(QSizeF(size));
            GLFramebuffer::popFramebuffer();
        }
    }
    ShaderManager::instance()->popShader();

    // 3. over time: shown = max(this frame, last frame fading) - no blinking in video
    const int prev = off->current;
    const int next = 1 - prev;
    GLFramebuffer::pushFramebuffer(off->shownFbo[next].get());
    ShaderManager::instance()->pushShader(m_holdShader.get());
    m_holdShader->setUniform(GLShader::Mat4Uniform::ModelViewProjectionMatrix, projection);
    m_holdShader->setUniform("maskSize", maskSize);
    m_holdShader->setUniform("decay", 0.88f);
    m_holdShader->setUniform("previous", 1);
    glActiveTexture(GL_TEXTURE1);
    off->shown[prev]->bind();
    glActiveTexture(GL_TEXTURE0);
    off->mask[0]->render(QSizeF(size));
    glActiveTexture(GL_TEXTURE1);
    off->shown[prev]->unbind();
    glActiveTexture(GL_TEXTURE0);
    ShaderManager::instance()->popShader();
    GLFramebuffer::popFramebuffer();
    off->current = next;
    return true;                                       // the result is in shown[current]
}

bool RetroEffect::matches(const QStringList &entries, const QString &windowClass)
{
    // window class is "resourceName resourceClass": an entry names one of them exactly, or
    // a prefix with "*" (so "steam" is the Steam client, "steam_app_*" its games)
    if (entries.isEmpty()) {
        return false;
    }
    const QStringList names = windowClass.toLower().split(QLatin1Char(' '), Qt::SkipEmptyParts);
    for (const QString &c : entries) {
        for (const QString &n : names) {
            if (c.endsWith(QLatin1Char('*')) ? n.startsWith(c.chopped(1)) : n == c) {
                return true;
            }
        }
    }
    return false;
}

// the app says what it shows (Wayland content-type-v1: a photo, a video, a game - players,
// viewers, games): the whole window is a picture, as a fullscreen one is - no guessing
static bool declaresContent(EffectWindow *w)
{
    SurfaceInterface *s = w->surface();
    return s && s->contentType() != ContentType::None;
}

bool RetroEffect::isMonoApp(const QString &windowClass) const
{
    return matches(m_monoClasses, windowClass);
}

bool RetroEffect::supported()
{
    return effects->isOpenGLCompositing();
}

void RetroEffect::readConfig()
{
    RetroConfig::self()->read();
    m_tint = RetroConfig::tint();
    m_mono = std::clamp<float>(RetroConfig::mono(), 0.0f, 1.0f);
    m_fade = std::clamp<float>(RetroConfig::fade(), 0.0f, 1.0f);
    m_panelMono = RetroConfig::panelMono();
    m_panelInset = std::clamp(RetroConfig::panelMonoInset(), 0, 64);
    m_monoClasses.clear();
    for (const QString &c : RetroConfig::monoClasses()) {
        if (!c.trimmed().isEmpty()) {
            m_monoClasses.append(c.trimmed().toLower());
        }
    }
    m_colorClasses.clear();
    for (const QString &c : RetroConfig::colorClasses()) {
        if (!c.trimmed().isEmpty()) {
            m_colorClasses.append(c.trimmed().toLower());
        }
    }
    m_phosphorApps = RetroConfig::phosphorApps();
    m_webClasses.clear();
    for (const QString &c : RetroConfig::webClasses()) {
        if (!c.trimmed().isEmpty()) {
            m_webClasses.append(c.trimmed().toLower());
        }
    }
    m_scanlines = std::clamp<float>(RetroConfig::scanlines(), 0.0f, 1.0f);
    m_glow = std::clamp<float>(RetroConfig::glow(), 0.0f, 1.0f);
    m_vignette = std::clamp<float>(RetroConfig::vignette(), 0.0f, 1.0f);
    m_lift = std::clamp<float>(RetroConfig::lift(), 0.0f, 0.2f);
    m_shaderDir = RetroConfig::shaderDir().trimmed();
    m_debugMask = RetroConfig::debugMask();
    m_maskFlipY = RetroConfig::maskFlipY();
    m_fillReach = std::clamp(RetroConfig::fillReach(), 0, 96);
}

bool RetroEffect::isActive() const
{
    return m_scanlines > 0 || m_glow > 0 || m_vignette > 0 || m_lift > 0 || m_mono > 0 || m_fade > 0 || m_panelMono
        || m_phosphorApps || !m_monoClasses.isEmpty();
}

void RetroEffect::reconfigure(ReconfigureFlags)
{
    readConfig();
    dropShaders();
    m_fullFrames = 3;
    effects->addRepaintFull();
}

int RetroEffect::requestedEffectChainPosition() const
{
    return 2;           // first in the chain: the tube wraps everything drawn after it
}

void RetroEffect::prePaintScreen(ScreenPrePaintData &data)
{
    if (m_fullFrames > 0) {
        data.mask |= PAINT_SCREEN_TRANSFORMED;   // fresh textures: paint all of them once
    }
    effects->prePaintScreen(data);
}

void RetroEffect::postPaintScreen()
{
    if (m_fullFrames > 0) {
        --m_fullFrames;
    }
    effects->postPaintScreen();
}

void RetroEffect::slotScreenRemoved(LogicalOutput *screen)
{
    if (auto it = m_offscreen.find(screen); it != m_offscreen.end()) {
        effects->makeOpenGLContextCurrent();
        m_offscreen.erase(it);
    }
}

RetroEffect::Offscreen *RetroEffect::ensure(const RenderTarget &renderTarget, const RenderViewport &viewport,
                                            LogicalOutput *screen)
{
    const QSize nativeSize = viewport.deviceSize();
    Offscreen &data = m_offscreen[screen];
    data.viewport = viewport.renderRect();
    data.color = renderTarget.colorDescription();
    const GLenum format = renderTarget.colorDescription() == ColorDescription::sRGB ? GL_RGBA8 : GL_RGBA16F;
    if (!data.texture || data.texture->size() != nativeSize || data.texture->internalFormat() != format) {
        data.texture = GLTexture::allocate(format, nativeSize);
        if (!data.texture) {
            return nullptr;
        }
        data.texture->setFilter(GL_LINEAR);
        data.texture->setWrapMode(GL_CLAMP_TO_EDGE);
        data.framebuffer = std::make_unique<GLFramebuffer>(data.texture.get());
        m_fullFrames = std::max(m_fullFrames, 2);
        effects->addRepaintFull();
    }
    return &data;
}

bool RetroEffect::paintScreen(const RenderTarget &renderTarget, const RenderViewport &viewport, int mask,
                              const Region &deviceRegion, LogicalOutput *screen)
{
    if (!m_shader) {
        m_shader = loadShader(QStringLiteral("retro.frag"));
        if (!m_shader) {
            qCCritical(AIWS_RETRO) << "AIWS Retro: the CRT shader did not compile; drawing without it";
        }
    }
    Offscreen *off = m_shader ? ensure(renderTarget, viewport, screen) : nullptr;
    if (!off) {
        return effects->paintScreen(renderTarget, viewport, mask, deviceRegion, screen);
    }

    // the scene, as it would have been drawn, into the tube's texture
    RenderTarget offTarget(off->framebuffer.get(), renderTarget.colorDescription());
    RenderViewport offViewport(viewport.renderRect(), viewport.scale(), offTarget, QPoint());
    GLFramebuffer::pushFramebuffer(off->framebuffer.get());
    const bool ok = effects->paintScreen(offTarget, offViewport, mask, deviceRegion, screen);
    GLFramebuffer::popFramebuffer();
    if (!ok) {
        return false;
    }

    // ... and onto the screen through the phosphor
    const auto scale = viewport.scale();

    // pure phosphor: the bar (panels, below their colour stripe) and the apps (every app, or
    // those in MonoClasses) - in an app, its pictures keep the colour mode's colours (the
    // picture mask). Anything above them keeps the screen's colours. Worked out in logical
    // coordinates, then mapped like KWin's own blits (the output's rotation and flips).
    QList<QVector4D> rects;
    QList<QVector4D> maskWeb;     // the browsers again, in the tube's texture (the picture mask)
    QList<QVector4D> maskAll;     // every rect again, in the tube's texture (how light each window is)
    int barCount = 0;
    int webCount = 0;
    int pureCount = 0;
    if (m_panelMono || m_phosphorApps || !m_monoClasses.isEmpty()) {
        const RectF screenRect = viewport.renderRect();
        Region bar;
        Region apps;
        Region web;
        Region pure;      // always-phosphor apps (MonoClasses): no pictures in them at all
        for (EffectWindow *w : effects->stackingOrder()) {
            if (!w->isVisible() || w->isMinimized() || !w->isOnCurrentDesktop() || w->isDesktop()) {
                continue;
            }
            RectF g = w->frameGeometry().intersected(screenRect);
            if (g.isEmpty()) {
                continue;
            }
            const bool dock = m_panelMono && w->isDock();
            bool app = false;
            bool always = false;
            bool browser = false;
            if (!dock) {
                const QString cls = w->windowClass();
                if (isMonoApp(cls)) {
                    app = true;
                    always = true;                       // always phosphor, whatever else
                } else if (m_phosphorApps && !w->isFullScreen() && !matches(m_colorClasses, cls) && !declaresContent(w)
                           && (w->isNormalWindow() || w->isDialog() || w->isUtility() || w->isMenu()
                               || w->isDropdownMenu() || w->isPopupMenu() || w->isTooltip() || w->isComboBox())) {
                    app = true;                       // any app: it matches the desktop
                }
                browser = app && matches(m_webClasses, cls);
            }
            const Rect whole = g.toAlignedRect();
            bar = bar.subtracted(whole);
            apps = apps.subtracted(whole);
            web = web.subtracted(whole);
            pure = pure.subtracted(whole);
            if (dock) {
                g.setTop(std::min(g.bottom(), g.top() + m_panelInset));
                bar = bar.united(g.toAlignedRect());
            } else if (always && !browser) {
                pure = pure.united(whole);
            } else if (browser) {
                web = web.united(whole);
            } else if (app) {
                apps = apps.united(whole);
            }
        }
        auto add = [&](const Region &region, int limit) {
            for (const Rect &r : region.rects()) {
                if (rects.size() >= limit) {
                    break;
                }
                const RectF d = viewport.mapToRenderTarget(RectF(r.x(), r.y(), r.width(), r.height()));
                rects.append(QVector4D(d.left(), d.top(), d.left() + d.width(), d.top() + d.height()));
                const RectF m = offViewport.mapToRenderTarget(RectF(r.x(), r.y(), r.width(), r.height()));
                maskAll.append(QVector4D(m.left(), m.top(), m.left() + m.width(), m.top() + m.height()));
            }
        };
        add(bar, 4);
        barCount = rects.size();
        add(web, barCount + 14);
        webCount = rects.size() - barCount;
        add(pure, barCount + webCount + 6);
        pureCount = rects.size() - barCount - webCount;
        add(apps, 32);
        for (const Rect &r : web.rects()) {
            if (maskWeb.size() >= 16) {
                break;
            }
            const RectF d = offViewport.mapToRenderTarget(RectF(r.x(), r.y(), r.width(), r.height()));
            maskWeb.append(QVector4D(d.left(), d.top(), d.left() + d.width(), d.top() + d.height()));
        }
    }
    const bool pictures = rects.size() > barCount && buildPictureMask(off, maskWeb);
    const bool winLight = pictures && buildWindowLight(off, maskAll);

    ShaderManager::instance()->pushShader(m_shader.get());
    QMatrix4x4 matrix;
    matrix.translate(off->viewport.x() * scale, off->viewport.y() * scale);
    m_shader->setUniform(GLShader::Mat4Uniform::ModelViewProjectionMatrix, viewport.projectionMatrix() * matrix);
    m_shader->setColorspaceUniforms(off->color, renderTarget.colorDescription(), RenderingIntent::Perceptual);
    m_shader->setUniform("tint", QVector3D(m_tint.redF(), m_tint.greenF(), m_tint.blueF()));
    m_shader->setUniform("mono", m_mono);
    m_shader->setUniform("fade", m_fade);
    m_shader->setUniform("monoCount", int(rects.size()));
    m_shader->setUniform("barCount", barCount);
    m_shader->setUniform("webCount", webCount);
    m_shader->setUniform("pureCount", pureCount);
    m_shader->setUniform("pictures", pictures ? 1 : 0);
    m_shader->setUniform("debugMask", m_debugMask);
    m_shader->setUniform("maskTex", 1);
    m_shader->setUniform("winLight", 2);
    m_shader->setUniform("haveWinLight", winLight ? 1 : 0);
    if (pictures) {
        glActiveTexture(GL_TEXTURE1);
        off->shown[off->current]->bind();
        glActiveTexture(GL_TEXTURE0);
    }
    if (winLight) {
        glActiveTexture(GL_TEXTURE2);
        off->win->bind();
        glActiveTexture(GL_TEXTURE0);
    }
    for (int i = 0; i < rects.size(); ++i) {
        m_shader->setUniform(QStringLiteral("monoRects[%1]").arg(i).toLatin1().constData(), rects[i]);
    }
    m_shader->setUniform("targetHeight", float(renderTarget.size().height()));
    m_shader->setUniform("scanlines", m_scanlines);
    m_shader->setUniform("glow", m_glow);
    m_shader->setUniform("vignette", m_vignette);
    m_shader->setUniform("lift", m_lift);
    m_shader->setUniform("scanPeriod", float(std::max(2.0, std::round(3.0 * scale))));
    m_shader->setUniform("texSize", QVector2D(off->texture->width(), off->texture->height()));
    off->texture->render(off->viewport.size() * scale);
    ShaderManager::instance()->popShader();
    if (pictures) {
        glActiveTexture(GL_TEXTURE1);
        off->shown[off->current]->unbind();
        glActiveTexture(GL_TEXTURE0);
    }
    if (winLight) {
        glActiveTexture(GL_TEXTURE2);
        off->win->unbind();
        glActiveTexture(GL_TEXTURE0);
    }
    return true;
}

} // namespace AiwsRetro

#include "moc_retro.cpp"
