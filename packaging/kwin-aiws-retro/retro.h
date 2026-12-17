/*
    AIWS Retro: the CRT. The whole screen through one phosphor tube: the scene is
    drawn into an offscreen texture (as KWin's zoom effect does), then onto the
    output through a shader with bloom, a faintly lit raster and darker edges.
    SPDX-License-Identifier: GPL-2.0-or-later
*/
#pragma once

#include <QColor>
#include <QList>
#include <QStringList>
#include <QVector4D>
#include <map>
#include <memory>

#include "core/colorspace.h"
#include "effect/effect.h"
#include "opengl/glshadermanager.h"

namespace KWin
{
class GLFramebuffer;
class GLTexture;
class LogicalOutput;
}

namespace AiwsRetro
{

class RetroEffect : public KWin::Effect
{
    Q_OBJECT

public:
    RetroEffect();
    ~RetroEffect() override;

    bool isActive() const override;
    void reconfigure(ReconfigureFlags flags) override;
    int requestedEffectChainPosition() const override;
    void prePaintScreen(KWin::ScreenPrePaintData &data) override;
    bool paintScreen(const KWin::RenderTarget &renderTarget, const KWin::RenderViewport &viewport, int mask,
                     const KWin::Region &deviceRegion, KWin::LogicalOutput *screen) override;
    void postPaintScreen() override;

    static bool supported();

private Q_SLOTS:
    void slotScreenRemoved(KWin::LogicalOutput *screen);

private:
    struct Offscreen
    {
        std::unique_ptr<KWin::GLTexture> texture;
        std::unique_ptr<KWin::GLFramebuffer> framebuffer;
        KWin::RectF viewport;
        std::shared_ptr<KWin::ColorDescription> color = KWin::ColorDescription::sRGB;
        // where the pictures are (1/8 size; two for the clean-up passes)
        std::unique_ptr<KWin::GLTexture> mask[2];
        std::unique_ptr<KWin::GLFramebuffer> maskFbo[2];
        std::unique_ptr<KWin::GLTexture> shown[2];       // the mask over time (ping-pong)
        std::unique_ptr<KWin::GLFramebuffer> shownFbo[2];
        int current = 0;                                  // which of shown[] the screen uses
        std::unique_ptr<KWin::GLTexture> win;             // how light each window is (winlight.frag)
        std::unique_ptr<KWin::GLFramebuffer> winFbo;
    };
    Offscreen *ensure(const KWin::RenderTarget &renderTarget, const KWin::RenderViewport &viewport,
                      KWin::LogicalOutput *screen);
    void readConfig();
    bool isMonoApp(const QString &windowClass) const;
    bool buildPictureMask(Offscreen *off, const QList<QVector4D> &webRects);
    bool buildWindowLight(Offscreen *off, const QList<QVector4D> &rects);
    std::unique_ptr<KWin::GLShader> loadShader(const QString &name) const;
    void dropShaders();
    static bool matches(const QStringList &entries, const QString &windowClass);

    // what a window is, for the shader (retro.frag region())
    enum Kind { KindOther = 0, KindBar = 1, KindApp = 2, KindWeb = 3, KindPure = 4, KindPicture = 5, KindViewer = 6 };
    static constexpr int MaxRects = 64;   // retro.frag monoRects[], winlight.frag rects[]

    QColor m_tint;
    float m_mono = 0.0f;
    float m_fade = 0.0f;
    bool m_panelMono = false;
    QStringList m_monoClasses;
    QStringList m_colorClasses;
    QStringList m_webClasses;
    QStringList m_viewerClasses;
    QStringList m_barClasses;       // windows laid over a panel that are part of the bar
    QStringList m_pictureClasses;
    bool m_phosphorApps = false;
    int m_panelInset = 5;
    float m_scanlines = 0.0f;
    float m_glow = 0.0f;
    float m_vignette = 0.0f;
    float m_lift = 0.0f;
    QString m_shaderDir;          // development: shaders read from here instead of the built-in ones
    int m_debugMask = 0;
    bool m_maskFlipY = true;
    int m_fillReach = 64;         // blocks a picture fills along a row or column per pass
    float m_brightness = 1.0f;    // the picture controls (Control Center): brightness,
    float m_contrast = 0.0f;      //   contrast (soft paper blacks .. deep blacks),
    float m_gamma = 1.0f;         //   gamma
    float m_paperWarmth = 0.3f;   // the paper: front-light warmth -1 cool .. 1 warm,
    float m_paperWhite = 0.88f;   //   paper white (Oklab L), the strongest colour (Oklab C),
    float m_paperChroma = 0.075f; //   matte grain 0..1, ink levels per channel (0 smooth)
    float m_paperGrain = 0.4f;
    int m_paperLevels = 0;
    int m_fullFrames = 3;         // paint whole screens into fresh textures first
    std::map<KWin::LogicalOutput *, Offscreen> m_offscreen;
    std::unique_ptr<KWin::GLShader> m_shader;
    bool m_shaderFailed = false;  // the CRT shader did not compile: never retried per frame
    std::unique_ptr<KWin::GLShader> m_maskShader;
    std::unique_ptr<KWin::GLShader> m_morphShader;
    std::unique_ptr<KWin::GLShader> m_holdShader;
    std::unique_ptr<KWin::GLShader> m_winShader;
};

} // namespace AiwsRetro
