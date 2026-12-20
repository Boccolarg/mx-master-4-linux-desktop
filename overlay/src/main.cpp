#include <QCommandLineParser>
#include <QCursor>
#include <QDBusConnection>
#include <QGuiApplication>
#include <QIcon>
#include <QLoggingCategory>
#include <QPainter>
#include <QPixmap>
#include <QQmlContext>
#include <QQmlEngine>
#include <QQuickImageProvider>
#include <QQuickView>
#include <QQuickWindow>
#include <QScreen>
#include <QtGlobal>
#include <QTimer>
#include <QUrl>

#ifdef Q_OS_LINUX
#include <sys/prctl.h>
#endif

#include "DaemonHaptics.h"
#include "IconTint.h"
#include "MenuConfig.h"
#include "MprisController.h"
#include "OverlayService.h"
#include "PlatformWindow.h"
#include "RadialController.h"
#include "RawIni.h"
#include "RingSize.h"
#include "VolumeController.h"
#include "WindowList.h"

Q_LOGGING_CATEGORY(lcMain, "mx4.main", QtInfoMsg)

using namespace mx4;

namespace {

// The ring is drawn at a scale that makes it a share of the height of the
// screen it opens on ([radial] size, common/RingSize.h); at a scale of 1.0 it
// is 460 px across in an 800 px window, whose margin holds an open group's fan
// and a media ring's track line and volume gauge.

// Media-ring actions run inside the overlay: seek step and volume step.
constexpr qlonglong kSeekStepUs = 10LL * 1000 * 1000;
constexpr int kVolumeStepPct = 5;

// Serves freedesktop theme icons to QML as "image://theme/<icon-name>".
// Falls back to a transparent pixmap when the icon is absent, so QML never
// shows a broken-image box and never crashes. With a tint ([radial]
// icon_color), flat single-colour icons are painted in it (IconTint.h).
// Two more kinds, for the Window switcher's apps: an absolute path (an app's
// Icon= file) and "x11-window:<id>" (a window's own icon, WindowList.h).
class ThemeIconProvider : public QQuickImageProvider
{
public:
    explicit ThemeIconProvider(const QColor &tint = QColor())
        : QQuickImageProvider(QQuickImageProvider::Pixmap)
        , m_tint(tint)
    { }

    QPixmap requestPixmap(const QString &id, QSize *size,
                          const QSize &requestedSize) override
    {
        const int dim = requestedSize.width() > 0 ? requestedSize.width() : 48;
        quint32 window = 0;
        QPixmap pm;
        if (windowlist::parseIconId(id, &window)) {
            const QImage image = windowlist::windowIcon(window, dim);
            if (!image.isNull()) {
                pm = QPixmap::fromImage(image.scaled(
                    dim, dim, Qt::KeepAspectRatio, Qt::SmoothTransformation));
            }
            if (size) {
                *size = pm.isNull() ? QSize(dim, dim) : pm.size();
            }
            if (pm.isNull()) {
                pm = QPixmap(dim, dim);
                pm.fill(Qt::transparent);
            }
            return pm; // an app's logo: never tinted
        }
        const QString path = QUrl::fromPercentEncoding(id.toUtf8());
        QIcon icon = path.startsWith(QLatin1Char('/')) ? QIcon(path)
                                                       : QIcon::fromTheme(id);
        pm = icon.isNull() ? QPixmap() : icon.pixmap(QSize(dim, dim));
        if (pm.isNull()) {
            pm = QPixmap(dim, dim);
            pm.fill(Qt::transparent);
        } else if (m_tint.isValid()) {
            const qreal dpr = pm.devicePixelRatio();
            pm = QPixmap::fromImage(tintFlatIcon(pm.toImage(), m_tint));
            pm.setDevicePixelRatio(dpr);
        }
        if (size) {
            *size = pm.size();
        }
        return pm;
    }

private:
    QColor m_tint;
};

// The screen the ring opens on: the one under the pointer.
QScreen *screenForShow()
{
    QScreen *screen = QGuiApplication::screenAt(QCursor::pos());
    return screen ? screen : QGuiApplication::primaryScreen();
}

// The drawing scale for that screen, from [radial] size.
double ringScaleFor(QScreen *screen)
{
    const RawIni ini = RawIni::load(MenuConfig::configPath());
    const double share
        = ringsize::share(ini.value(QStringLiteral("radial/size")).toString());
    return ringsize::scale(share, screen ? screen->geometry().height() : 0);
}

// Overlay look, from [radial] in config.ini:
//   opacity              = 20..100     fill opacity of the ring in percent
//                                      (100 = solid; floor keeps it visible;
//                                      default 82 = the original translucent
//                                      look)
//   icons_follow_opacity = true|false  icons/labels fade with the ring, or
//                                      stay fully opaque
//   backdrop             = true|false  dim square behind the ring
//   icon_color           = #rrggbb     paint flat (single-colour) icons in it;
//                                      empty = as the icon theme draws them
//   size                 = small|medium|large|extra-large, or a percentage:
//                                      the ring's share of the screen height
// Read on every show so edits apply without restarting the overlay.
constexpr int kMinRingOpacityPct = 20;
constexpr int kDefaultRingOpacityPct = 82;

bool iniBool(const RawIni &ini, const QString &key, bool fallback)
{
    const QString s = ini.value(key).toString().trimmed().toLower();
    if (s.isEmpty()) {
        return fallback;
    }
    if (s == QLatin1String("false") || s == QLatin1String("0")
        || s == QLatin1String("no") || s == QLatin1String("off")) {
        return false;
    }
    return true;
}

QColor iconTint()
{
    const RawIni ini = RawIni::load(MenuConfig::configPath());
    return iconColorFrom(
        ini.value(QStringLiteral("radial/icon_color")).toString());
}

void applyAppearance(QQuickView *view)
{
    const RawIni ini = RawIni::load(MenuConfig::configPath());
    bool ok = false;
    int pct = ini.value(QStringLiteral("radial/opacity"), kDefaultRingOpacityPct)
                  .toInt(&ok);
    pct = ok ? qBound(kMinRingOpacityPct, pct, 100) : kDefaultRingOpacityPct;
    QQmlContext *ctx = view->rootContext();
    ctx->setContextProperty(QStringLiteral("ringOpacity"), pct / 100.0);
    ctx->setContextProperty(
        QStringLiteral("iconsFollowOpacity"),
        iniBool(ini, QStringLiteral("radial/icons_follow_opacity"), true));
    ctx->setContextProperty(
        QStringLiteral("showBackdrop"),
        iniBool(ini, QStringLiteral("radial/backdrop"), true));
}

// Build (or rebuild) the QQuickView for a fresh menu show. Returns a raw
// pointer owned by the QObject tree (parented to app).
QQuickView *makeView(QGuiApplication &app, RadialController *controller,
    PlatformWindow *platform, MprisController *mpris, VolumeController *volume,
    double scale, const QSize &size)
{
    // QQuickView's parent must be a QWindow; we manage its lifetime explicitly
    // via deleteLater() on hide, so it takes no parent here (no leak).
    Q_UNUSED(app);
    auto *view = new QQuickView();
    view->setResizeMode(QQuickView::SizeRootObjectToView);
    view->resize(size);

    // Engine takes ownership of the provider.
    view->engine()->addImageProvider(
        QStringLiteral("theme"), new ThemeIconProvider(iconTint()));

    view->rootContext()->setContextProperty(QStringLiteral("Radial"),
                                             controller);
    // The playing track and the volume, drawn while a media ring is shown.
    view->rootContext()->setContextProperty(QStringLiteral("Media"), mpris);
    view->rootContext()->setContextProperty(QStringLiteral("Volume"), volume);
    view->rootContext()->setContextProperty(QStringLiteral("ringScale"), scale);
    applyAppearance(view);

    // Backend-appropriate frameless/translucent/top-most setup BEFORE loading
    // the QML so the surface role is set before first map.
    platform->configure(view, size);

    view->setSource(QUrl(QStringLiteral("qrc:/qml/RadialMenu.qml")));
    if (view->status() == QQuickView::Error) {
        const auto errs = view->errors();
        for (const auto &e : errs) {
            qCCritical(lcMain) << "QML error:" << e.toString();
        }
    }
    return view;
}

} // namespace

int main(int argc, char *argv[])
{
    QGuiApplication app(argc, argv);
    app.setApplicationName(QStringLiteral("mx4-radial"));
    app.setOrganizationName(QStringLiteral("usidiamond"));
    app.setApplicationVersion(QStringLiteral("0.1.0"));

    QCommandLineParser parser;
    parser.setApplicationDescription(
        QStringLiteral("MX Master 4 radial menu overlay"));
    parser.addHelpOption();
    parser.addVersionOption();
    QCommandLineOption demoOpt(
        QStringList{QStringLiteral("demo")},
        QStringLiteral("Show the menu immediately and quit on dismiss "
                       "(standalone, no daemon needed)."));
    QCommandLineOption menuOpt(
        QStringList{QStringLiteral("menu")},
        QStringLiteral("Menu id to show (default 'default')."),
        QStringLiteral("id"), QStringLiteral("default"));
    parser.addOption(demoOpt);
    parser.addOption(menuOpt);
    parser.process(app);

    const bool demo = parser.isSet(demoOpt);
    const QString cliMenuId = parser.value(menuOpt);

    // --- core objects (all parented to app -> no leaks) -------------------
    auto *haptics = new DaemonHaptics(&app);
    auto *controller = new RadialController(haptics, &app);
    auto *platform = new PlatformWindow(&app);
    auto *mpris = new MprisController(&app);   // the media ring's track
    auto *volume = new VolumeController(&app); // and its volume gauge

    // The currently-shown view (recreated per Show so the surface role is fresh
    // on Wayland). nullptr when hidden.
    QQuickView *view = nullptr;

    // Helper to hide & destroy the current view (and stop the media polls).
    auto hideView = [&view, mpris, volume]() {
        if (view) {
            view->hide();
            view->deleteLater();
            view = nullptr;
        }
        mpris->suspend();
        volume->suspend();
    };

    // A media ring follows the player and the volume while it is shown. Queued,
    // so the ring draws first and the (bounded, blocking) player scan follows.
    QObject::connect(
        controller, &RadialController::menuChanged, &app,
        [&view, controller, mpris, volume]() {
            if (view && controller->mediaMode()) {
                mpris->refresh();
                volume->refresh();
            } else {
                mpris->suspend();
                volume->suspend();
            }
        },
        Qt::QueuedConnection);

    // Media actions picked in a media ring run here, not through the helper.
    QObject::connect(controller, &RadialController::mediaActionRequested, &app,
        [mpris, volume](const QString &verb) {
            if (verb == QLatin1String("play-pause")) {
                mpris->playPause();
            } else if (verb == QLatin1String("next")) {
                mpris->next();
            } else if (verb == QLatin1String("previous")) {
                mpris->previous();
            } else if (verb == QLatin1String("forward")) {
                mpris->seekBy(kSeekStepUs);
            } else if (verb == QLatin1String("rewind")) {
                mpris->seekBy(-kSeekStepUs);
            } else if (verb == QLatin1String("volume-up")) {
                volume->stepBy(kVolumeStepPct);
            } else if (verb == QLatin1String("volume-down")) {
                volume->stepBy(-kVolumeStepPct);
            } else if (verb == QLatin1String("mute")) {
                volume->toggleMute();
            } else if (verb == QLatin1String("raise")) {
                // A player that cannot raise itself is opened from its .desktop
                // entry, which brings a running single-instance app forward.
                if (!mpris->raise() && !mpris->desktopEntry().isEmpty()) {
                    RadialController::startProgram(
                        {QStringLiteral("gtk-launch"), mpris->desktopEntry()});
                }
            }
        });

    // Helper to (re)show the menu for a given menu id (selects the config
    // section; empty/"default" -> [radial]).
    auto showView = [&](const QString &menuId) {
        if (view) {
            hideView();
        }
        // The window the ring opens over, before the ring takes the focus (a
        // Window switcher marks it).
        windowlist::noteActiveWindow();
        // Reload config each show so live edits land without a restart. The
        // menu id selects the [radial:<id>] section (falls back to [radial]).
        MenuConfig fresh(menuId.isEmpty() ? QStringLiteral("default") : menuId);
        controller->setMenu(fresh);
        // Sized for the screen under the pointer, where it opens.
        const double scale = ringScaleFor(screenForShow());
        const int side = qRound(ringsize::kDesignWindow * scale);
        const QSize size(side, side);
        view = makeView(app, controller, platform, mpris, volume, scale, size);
        // Position (and bind to the cursor's screen) BEFORE show: an X11 WM maps
        // a Qt::Tool window at its own default first, and a post-map move is
        // unreliable / can leave the ring on the primary monitor. Placing it
        // pre-map lands it on the monitor the pointer is on.
        platform->positionForShow(view, size);
        view->show();
        view->requestActivate();
    };

    // The overlay's D-Bus service (created below in non-demo mode). Declared
    // here so the dismiss wiring can notify it when the ring closes.
    OverlayService *service = nullptr;

    // controller -> dismiss wiring (Escape / commit / outside click).
    QObject::connect(controller, &RadialController::dismissRequested,
                     &app, [&]() {
        hideView();
        if (service) {
            service->notifyDismissed(); // tell the daemon the overlay closed
        }
        if (demo) {
            QTimer::singleShot(120, &app, &QGuiApplication::quit);
        }
    });

    // A window picked in a Window switcher: queued, so it is brought forward
    // after the ring has hidden (the dismiss above runs first) and the focus
    // does not fall back to the window the ring was opened over.
    QObject::connect(
        controller, &RadialController::windowActivationRequested, &app,
        [](uint windowId) { windowlist::activate(windowId); },
        Qt::QueuedConnection);
    // A window middle-clicked there: closed while the ring stays open.
    QObject::connect(controller, &RadialController::windowCloseRequested, &app,
        [](uint windowId) { windowlist::close(windowId); });

    // --- D-Bus Overlay service (skipped in demo for standalone runnability) -
    if (!demo) {
#ifdef Q_OS_LINUX
        // Every program the ring opens inherits the no_new_privs flag, and
        // sudo/pkexec then refuse to run in it. Our unit no longer sets it, so
        // this catches an old unit file or a parent that sets it.
        if (prctl(PR_GET_NO_NEW_PRIVS, 0, 0, 0, 0) == 1) {
            qCWarning(lcMain)
                << "running with NoNewPrivileges: programs opened from the ring"
                << "cannot use sudo or pkexec. Start the overlay from an"
                << "up-to-date mx4-overlay.service, which doesn't set it.";
        }
#endif
        service = new OverlayService(&app);

        QObject::connect(service, &OverlayService::showRequested, &app,
            [&](const QString &menuId) {
                // An empty menu id from the bus falls back to the
                // CLI default (--menu), then to [radial].
                showView(menuId.isEmpty() ? cliMenuId : menuId);
            });
        QObject::connect(service, &OverlayService::hideRequested,
                         &app, [&]() {
                             hideView();
                             service->notifyDismissed();
                         });

        // Flick (thumb-slide) ring: open the ring in flick mode, then let the
        // daemon steer the highlight by direction and commit it on release.
        QObject::connect(service, &OverlayService::showFlickRequested,
                         &app, [&](const QString &menuId) {
                             showView(menuId.isEmpty() ? cliMenuId : menuId);
                             controller->beginFlick();
                         });
        // A hold opened a ring and then slid: steer that ring in place.
        QObject::connect(
            service, &OverlayService::beginFlickRequested, &app, [&]() {
                if (view) {
                    controller->beginFlick();
                }
            });
        QObject::connect(service, &OverlayService::flickVectorChanged,
                         controller, &RadialController::setFlickVector);
        QObject::connect(service, &OverlayService::flickCommitRequested,
            controller, &RadialController::commitFlick);

        // Programmatic Commit/Activate: ensure the menu is loaded (show it if
        // hidden, so the controller holds the right segments), then drive the
        // SAME commit path a user release would. The commit emits dismissed,
        // which tears the view down — full show->commit->launch, no tap needed.
        // These are plain handlers (not signals), so QtDBus never tries to relay
        // them and there is no spurious "pointers not supported" warning.
        service->setCommitHandler([&](const QString &actionId) -> bool {
            if (!view) {
                showView(cliMenuId);
            }
            return controller->commitById(actionId);
        });
        service->setActivateHandler([&](int index) -> bool {
            if (!view) {
                showView(cliMenuId);
            }
            return controller->commitByIndex(index);
        });

        // Bridge the controller's choice out over the bus.
        QObject::connect(controller, &RadialController::actionChosen,
                         service, &OverlayService::ActionChosen);

        QDBusConnection bus = QDBusConnection::sessionBus();
        if (!bus.isConnected()) {
            qCWarning(lcMain) << "no session bus; running headless idle";
        } else {
            if (!bus.registerObject(
                    QString::fromLatin1(OverlayService::objectPath()),
                    service,
                    QDBusConnection::ExportScriptableContents)) {
                qCWarning(lcMain) << "failed to register D-Bus object"
                                  << OverlayService::objectPath();
            }
            if (!bus.registerService(
                    QString::fromLatin1(OverlayService::busName()))) {
                // We own a name distinct from the daemon's, so a failure here
                // means another overlay instance is already running. The object
                // is still exported on this connection; log & continue.
                qCWarning(lcMain) << "could not own bus name"
                                  << OverlayService::busName()
                                  << "(another overlay running?); object still"
                                  << "exported";
            } else {
                qCInfo(lcMain) << "registered" << OverlayService::busName()
                               << "waiting for Show()";
            }
        }
        // Read the installed apps while idle, so the first Window switcher
        // ring opens without that wait.
        QTimer::singleShot(2000, &app, [] { windowlist::warmUp(); });
    }

    // --- run --------------------------------------------------------------
    if (demo) {
        // Show immediately. A safety timer auto-dismisses so the process never
        // hangs forever in a headless CI even if no input arrives.
        showView(cliMenuId);
        QTimer::singleShot(15000, &app, [&]() {
            qCInfo(lcMain) << "demo safety timeout; dismissing";
            controller->cancel();
        });
    }

    return app.exec();
}
