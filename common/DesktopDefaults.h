#ifndef MX4_DESKTOPDEFAULTS_H
#define MX4_DESKTOPDEFAULTS_H

// Desktop-aware defaults for the Actions Ring, shared by the overlay
// (MenuConfig) and the settings window (ConfigModel) so both show the same
// built-in ring. The daemon's config.py mirrors taskManager() and
// currentDesktop() for the center action it writes on first run.
//
// Every choice is "first one that is installed", with the running desktop's
// own tool tried first: on Cinnamon the ring uses Cinnamon's D-Bus actions,
// its menu and its screensaver; on Plasma, KWin and KRunner; elsewhere the
// generic tools. Header-only; needs QtCore and QtGui (for theme icon lookup).

#include <QIcon>
#include <QStandardPaths>
#include <QString>
#include <QStringList>
#include <QVector>

#include <functional>

namespace mx4::defaults {

enum class Desktop { Cinnamon, Plasma, LXQt, Other };

// XDG_CURRENT_DESKTOP is a colon list ("X-Cinnamon", "KDE", "LXQt",
// "ubuntu:GNOME"); DESKTOP_SESSION is the fallback when it is unset.
inline Desktop desktopFromNames(
    const QString &xdgCurrentDesktop, const QString &desktopSession = QString())
{
    QStringList names
        = xdgCurrentDesktop.split(QLatin1Char(':'), Qt::SkipEmptyParts);
    if (names.isEmpty()) {
        names = {desktopSession};
    }
    for (const QString &raw : names) {
        const QString name = raw.trimmed().toLower();
        if (name == QLatin1String("x-cinnamon")
            || name == QLatin1String("cinnamon")) {
            return Desktop::Cinnamon;
        }
        if (name == QLatin1String("kde") || name == QLatin1String("plasma")) {
            return Desktop::Plasma;
        }
        if (name == QLatin1String("lxqt")) {
            return Desktop::LXQt;
        }
    }
    return Desktop::Other;
}

inline Desktop currentDesktop()
{
    return desktopFromNames(qEnvironmentVariable("XDG_CURRENT_DESKTOP"),
        qEnvironmentVariable("DESKTOP_SESSION"));
}

// What is installed on this machine. Tests replace both lookups.
struct Environment
{
    Desktop desktop = currentDesktop();
    std::function<bool(const QString &)> hasProgram = [](const QString &name) {
        return !QStandardPaths::findExecutable(name).isEmpty();
    };
    std::function<bool(const QString &)> hasIcon
        = [](const QString &name) { return QIcon::hasThemeIcon(name); };
};

// One ring slot. An empty argv means "does nothing" (a placeholder slot); a
// submenu opens that ring instead of running anything.
struct Slot
{
    QString id;
    QString label;
    QString icon;
    QStringList argv;
    QString submenu = {};
};

// The built-in Media controls ring: what a slot with "submenu = media" opens,
// and what a hold of the thumb panel opens by default. A [radial:media]
// section in config.ini replaces it.
inline constexpr char kMediaRing[] = "media";

// A ring with "style = media" shows the playing track, a volume gauge and
// runs its media actions inside the overlay, staying open between them.
inline constexpr char kMediaStyle[] = "media";

// Media actions, run by the mx4-media helper (or inside the overlay while a
// media ring is up). Keep in step with MEDIA_ACTIONS in settings/model.py
// and with packaging/bin/mx4-media.
inline const QStringList &mediaVerbs()
{
    static const QStringList verbs = {QStringLiteral("play-pause"),
        QStringLiteral("next"), QStringLiteral("previous"),
        QStringLiteral("forward"), QStringLiteral("rewind"),
        QStringLiteral("volume-up"), QStringLiteral("volume-down"),
        QStringLiteral("mute"), QStringLiteral("raise")};
    return verbs;
}

// The media action a command runs: "mx4-media next" -> "next". A bare helper
// plays or pauses, and the older mx4-playpause name works the same. Empty
// when the command is anything else.
inline QString mediaVerb(const QStringList &argv)
{
    if (argv.isEmpty()) {
        return {};
    }
    const QString program = argv.first().section(QLatin1Char('/'), -1);
    if (program != QLatin1String("mx4-media")
        && program != QLatin1String("mx4-playpause")) {
        return {};
    }
    if (argv.size() == 1) {
        return QStringLiteral("play-pause");
    }
    if (argv.size() > 2) {
        return {};
    }
    const QString verb = argv.at(1);
    if (verb == QLatin1String("toggle")) {
        return QStringLiteral("play-pause");
    }
    if (verb == QLatin1String("prev")) {
        return QStringLiteral("previous");
    }
    return mediaVerbs().contains(verb) ? verb : QString();
}

inline QStringList mediaCommand(const QString &verb)
{
    return {QStringLiteral("mx4-media"), verb};
}

// The built-in Screenshot ring: what a slot with "submenu = screenshot" opens.
// A [radial:screenshot] section in config.ini replaces it.
inline constexpr char kScreenshotRing[] = "screenshot";

// Screenshot actions, run by the mx4-screenshot helper. Keep in step with
// SCREENSHOT_ACTIONS in settings/model.py and packaging/bin/mx4-screenshot.
inline const QStringList &screenshotVerbs()
{
    static const QStringList verbs = {QStringLiteral("area"),
        QStringLiteral("window"), QStringLiteral("screen"),
        QStringLiteral("area-copy"), QStringLiteral("window-copy"),
        QStringLiteral("screen-copy"), QStringLiteral("timer"),
        QStringLiteral("tool"), QStringLiteral("folder")};
    return verbs;
}

inline QStringList screenshotCommand(const QString &verb)
{
    return {QStringLiteral("mx4-screenshot"), verb};
}

// The built-in Window ring: what a slot with "submenu = window" opens. A
// [radial:window] section in config.ini replaces it.
inline constexpr char kWindowRing[] = "window";

// Window actions, run by the mx4-window helper on the window the ring was
// opened over. Keep in step with WINDOW_ACTIONS in settings/model.py and
// packaging/bin/mx4-window.
inline const QStringList &windowVerbs()
{
    static const QStringList verbs = {QStringLiteral("maximize"),
        QStringLiteral("minimize"), QStringLiteral("close"),
        QStringLiteral("tile-left"), QStringLiteral("tile-right"),
        QStringLiteral("tile-up"), QStringLiteral("tile-down"),
        QStringLiteral("above"), QStringLiteral("fullscreen"),
        QStringLiteral("center"), QStringLiteral("next-monitor")};
    return verbs;
}

inline QStringList windowCommand(const QString &verb)
{
    return {QStringLiteral("mx4-window"), verb};
}

// The built-in Power ring ("submenu = power") and Workspaces ring
// ("submenu = workspaces"); [radial:power] / [radial:workspaces] replace them.
inline constexpr char kPowerRing[] = "power";
inline constexpr char kWorkspaceRing[] = "workspaces";

// The built-in Window switcher ring ("submenu = open-windows"): filled, each
// time it opens, with the windows on this workspace and this monitor (see
// common/OpenWindows.h); picking one brings it forward. "style = windows" in
// a [radial:<id>] section makes any ring one; only its center is configured.
inline constexpr char kOpenWindowsRing[] = "open-windows";
inline constexpr char kWindowsStyle[] = "windows";

// Power actions, run by the mx4-power helper (log out, restart and shut down
// always ask first). Keep in step with POWER_ACTIONS in settings/model.py
// and packaging/bin/mx4-power.
inline const QStringList &powerVerbs()
{
    static const QStringList verbs = {QStringLiteral("lock"),
        QStringLiteral("screen-off"), QStringLiteral("suspend"),
        QStringLiteral("logout"), QStringLiteral("reboot"),
        QStringLiteral("shutdown"), QStringLiteral("switch-user")};
    return verbs;
}

inline QStringList powerCommand(const QString &verb)
{
    return {QStringLiteral("mx4-power"), verb};
}

// Workspace actions, run by the mx4-workspace helper. Keep in step with
// WORKSPACE_ACTIONS in settings/model.py and packaging/bin/mx4-workspace.
inline const QStringList &workspaceVerbs()
{
    static const QStringList verbs
        = {QStringLiteral("left"), QStringLiteral("right"),
            QStringLiteral("move-left"), QStringLiteral("move-right"),
            QStringLiteral("overview"), QStringLiteral("windows"),
            QStringLiteral("new"), QStringLiteral("desktop")};
    return verbs;
}

inline QStringList workspaceCommand(const QString &verb)
{
    return {QStringLiteral("mx4-workspace"), verb};
}

inline QStringList firstInstalled(const Environment &env,
    const QVector<QStringList> &candidates, const QStringList &fallback)
{
    for (const QStringList &argv : candidates) {
        if (!argv.isEmpty() && env.hasProgram(argv.first())) {
            return argv;
        }
    }
    return fallback;
}

// The first icon the theme has; otherwise the first name, so a theme that
// gains it later still shows it.
inline QString firstIcon(const Environment &env, const QStringList &names)
{
    for (const QString &name : names) {
        if (env.hasIcon(name)) {
            return name;
        }
    }
    return names.value(0);
}

// Center action. Keep the order in sync with config.py.
inline QStringList taskManager(const Environment &env)
{
    QVector<QStringList> candidates;
    switch (env.desktop) {
    case Desktop::Cinnamon:
        candidates << QStringList {QStringLiteral("gnome-system-monitor")};
        break;
    case Desktop::Plasma:
        candidates << QStringList {QStringLiteral("plasma-systemmonitor")};
        break;
    case Desktop::LXQt:
        candidates << QStringList {QStringLiteral("qps")}
                   << QStringList {QStringLiteral("lxtask")};
        break;
    case Desktop::Other:
        break;
    }
    candidates << QStringList {QStringLiteral("plasma-systemmonitor")}
               << QStringList {QStringLiteral("qps")}
               << QStringList {QStringLiteral("lxtask")}
               << QStringList {QStringLiteral("gnome-system-monitor")}
               << QStringList {QStringLiteral("ksysguard")};
    const QStringList htop = {
        QStringLiteral("xterm"), QStringLiteral("-e"), QStringLiteral("htop")};
    return firstInstalled(env, candidates, htop);
}

inline QStringList terminal(const Environment &env)
{
    // x-terminal-emulator is the system's chosen terminal on Debian and Mint.
    QVector<QStringList> candidates = {{QStringLiteral("x-terminal-emulator")}};
    switch (env.desktop) {
    case Desktop::Cinnamon:
        candidates << QStringList {QStringLiteral("gnome-terminal")};
        break;
    case Desktop::Plasma:
        candidates << QStringList {QStringLiteral("konsole")};
        break;
    case Desktop::LXQt:
        candidates << QStringList {QStringLiteral("qterminal")};
        break;
    case Desktop::Other:
        break;
    }
    for (const char *name : {"gnome-terminal", "konsole", "qterminal",
             "xfce4-terminal", "mate-terminal", "kitty", "alacritty", "foot"}) {
        candidates << QStringList {QString::fromLatin1(name)};
    }
    return firstInstalled(env, candidates, {QStringLiteral("xterm")});
}

// The desktop's application menu or launcher.
inline QStringList appLauncher(const Environment &env)
{
    QVector<QStringList> candidates;
    if (env.desktop == Desktop::Cinnamon) {
        // Cinnamon has no command or D-Bus call for its menu; Super is its
        // default menu key ("Super_L::Super_R").
        candidates << QStringList {QStringLiteral("xdotool"),
            QStringLiteral("key"), QStringLiteral("super")};
    }
    candidates << QStringList {QStringLiteral("krunner")}
               << QStringList {QStringLiteral("lxqt-runner")}
               << QStringList {QStringLiteral("rofi"), QStringLiteral("-show"),
                      QStringLiteral("drun")}
               << QStringList {QStringLiteral("wofi"), QStringLiteral("--show"),
                      QStringLiteral("drun")}
               << QStringList {QStringLiteral("ulauncher")}
               << QStringList {QStringLiteral("albert"),
                      QStringLiteral("toggle")}
               << QStringList {QStringLiteral("xfce4-appfinder")}
               << QStringList {QStringLiteral("synapse")}
               << QStringList {QStringLiteral("gmrun")}
               << QStringList {QStringLiteral("dmenu_run")};
    // Last resort: a terminal to launch apps from.
    return firstInstalled(env, candidates, terminal(env));
}

inline Slot taskManagerCenter(const Environment &env)
{
    return {QStringLiteral("taskmanager"), QStringLiteral("Task Manager"),
        QStringLiteral("utilities-system-monitor"), taskManager(env)};
}

// The built-in ring, clockwise from 12 o'clock. Programs are launched only if
// present: a missing one fails to start and is logged, never crashes.
inline QVector<Slot> builtinRing(const Environment &env)
{
    return {
        {QStringLiteral("appmenu"), QStringLiteral("Applications"),
            firstIcon(env,
                {QStringLiteral("applications-all"),
                    QStringLiteral("app-launcher"),
                    QStringLiteral("view-app-grid-symbolic"),
                    QStringLiteral("system-run")}),
            appLauncher(env)},
        {QStringLiteral("workspaces"), QStringLiteral("Workspaces"),
            firstIcon(env,
                {QStringLiteral("preferences-desktop-workspaces"),
                    QStringLiteral("virtual-desktops"),
                    QStringLiteral("workspace-switcher"),
                    QStringLiteral("user-desktop")}),
            {}, QString::fromLatin1(kWorkspaceRing)},
        {QStringLiteral("media"), QStringLiteral("Media"),
            firstIcon(env,
                {QStringLiteral("applications-multimedia"),
                    QStringLiteral("multimedia-player")}),
            {}, QString::fromLatin1(kMediaRing)},
        {QStringLiteral("screenshot"), QStringLiteral("Screenshot"),
            firstIcon(env,
                {QStringLiteral("org.gnome.Screenshot"),
                    QStringLiteral("applets-screenshooter"),
                    QStringLiteral("accessories-screenshot"),
                    QStringLiteral("spectacle")}),
            {}, QString::fromLatin1(kScreenshotRing)},
        {QStringLiteral("window"), QStringLiteral("Window"),
            firstIcon(env,
                {QStringLiteral("preferences-system-windows"),
                    QStringLiteral("window-duplicate")}),
            {}, QString::fromLatin1(kWindowRing)},
        {QStringLiteral("power"), QStringLiteral("Power"),
            firstIcon(env,
                {QStringLiteral("system-shutdown"),
                    QStringLiteral("system-log-out")}),
            {}, QString::fromLatin1(kPowerRing)},
        {QStringLiteral("terminal"), QStringLiteral("Terminal"),
            QStringLiteral("utilities-terminal"), terminal(env)},
        {QStringLiteral("custom"), QStringLiteral("Custom"),
            QStringLiteral("application-x-executable"), {}},
    };
}

// The Media controls ring's center when it opens on its own (a hold of the
// panel): play or pause what is playing. As a sub-ring its hub goes back.
inline Slot mediaCenter()
{
    return {QStringLiteral("playpause"), QStringLiteral("Play / Pause"),
        QStringLiteral("media-playback-start"),
        mediaCommand(QStringLiteral("play-pause"))};
}

// The Media controls ring, clockwise from 12 o'clock and mirrored left to
// right: play/pause on top, then Forward 10 s / Back 10 s, Next / Previous and
// Mute / Show Player down the two sides. The volume has no slots: the gauge
// around the ring and the wheel set it. As a sub-ring its hub goes back.
inline QVector<Slot> mediaRing(const Environment &env)
{
    const auto slot = [](const char *id, const char *label, const QString &icon,
                          const char *verb) {
        return Slot {QString::fromLatin1(id), QString::fromLatin1(label), icon,
            mediaCommand(QString::fromLatin1(verb))};
    };
    return {
        slot("playpause", "Play / Pause",
            QStringLiteral("media-playback-start"), "play-pause"),
        slot("forward", "Forward 10 s", QStringLiteral("media-seek-forward"),
            "forward"),
        slot("next", "Next", QStringLiteral("media-skip-forward"), "next"),
        slot("mute", "Mute", QStringLiteral("audio-volume-muted"), "mute"),
        slot("player", "Show Player",
            firstIcon(env,
                {QStringLiteral("go-jump"),
                    QStringLiteral("multimedia-player")}),
            "raise"),
        slot("previous", "Previous", QStringLiteral("media-skip-backward"),
            "previous"),
        slot("rewind", "Back 10 s", QStringLiteral("media-seek-backward"),
            "rewind"),
    };
}

// The Screenshot ring's center (shown when the ring is opened on its own; as
// a sub-ring its center goes back): select an area and save it.
inline Slot screenshotCenter()
{
    return {QStringLiteral("area"), QStringLiteral("Area"),
        QStringLiteral("edit-select-all"),
        screenshotCommand(QStringLiteral("area"))};
}

// The Screenshot ring, clockwise from 12 o'clock: saves on the right, the same
// shots copied to the clipboard on the left at the same height, the app's own
// options on top and the folder at the bottom.
inline QVector<Slot> screenshotRing(const Environment &env)
{
    Q_UNUSED(env);
    const auto slot = [](const char *id, const char *label, const char *icon,
                          const char *verb) {
        return Slot {QString::fromLatin1(id), QString::fromLatin1(label),
            QString::fromLatin1(icon),
            screenshotCommand(QString::fromLatin1(verb))};
    };
    return {
        slot("tool", "More options", "configure", "tool"),
        slot("area", "Area", "edit-select-all", "area"),
        slot("window", "Window", "window", "window"),
        slot("screen", "Screen", "view-fullscreen", "screen"),
        slot("folder", "Open folder", "document-open-folder", "folder"),
        slot("screencopy", "Copy screen", "edit-copy", "screen-copy"),
        slot("windowcopy", "Copy window", "edit-copy", "window-copy"),
        slot("areacopy", "Copy area", "edit-copy", "area-copy"),
    };
}

// The Window ring's center when it opens on its own: maximize or restore. As
// a sub-ring its hub goes back.
inline Slot windowCenter(const Environment &env)
{
    return {QStringLiteral("maximize"), QStringLiteral("Maximize"),
        firstIcon(env,
            {QStringLiteral("window-maximize-symbolic"),
                QStringLiteral("window-maximize")}),
        windowCommand(QStringLiteral("maximize"))};
}

// The Window ring, clockwise from 12 o'clock: where the window goes on the
// axes (maximize up, minimize down, the left and right halves to the sides),
// the window states on the upper diagonals (keep on top, fullscreen), Close
// and Center on the lower ones.
inline QVector<Slot> windowRing(const Environment &env)
{
    const auto slot = [](const char *id, const char *label, const QString &icon,
                          const char *verb) {
        return Slot {QString::fromLatin1(id), QString::fromLatin1(label), icon,
            windowCommand(QString::fromLatin1(verb))};
    };
    // The title-bar icons: the symbolic ones are drawn full size, the plain
    // ones (in Papirus) as small title-bar glyphs.
    const auto titleBar = [&env](const char *name) {
        const QString plain = QString::fromLatin1(name);
        return firstIcon(env, {plain + QStringLiteral("-symbolic"), plain});
    };
    const auto icon
        = [](const char *name) { return QString::fromLatin1(name); };
    return {
        slot("maximize", "Maximize", titleBar("window-maximize"), "maximize"),
        slot("above", "Keep on top", icon("window-pin"), "above"),
        slot("right", "Right half", icon("align-horizontal-right"),
            "tile-right"),
        slot("close", "Close", titleBar("window-close"), "close"),
        slot("minimize", "Minimize", titleBar("window-minimize"), "minimize"),
        slot("center", "Center", icon("align-horizontal-center"), "center"),
        slot("left", "Left half", icon("align-horizontal-left"), "tile-left"),
        slot("fullscreen", "Fullscreen", icon("view-fullscreen"), "fullscreen"),
    };
}

// The Power ring's center when it opens on its own: lock the screen.
inline Slot powerCenter()
{
    return {QStringLiteral("lock"), QStringLiteral("Lock"),
        QStringLiteral("system-lock-screen"),
        powerCommand(QStringLiteral("lock"))};
}

// The Power ring, clockwise from 12 o'clock: Lock on top, the ways to pause on
// the right (Screen off, Suspend), the ways to end the session on the left
// (Log out, Restart), Shut down at the bottom. Those three ask first.
inline QVector<Slot> powerRing(const Environment &env)
{
    Q_UNUSED(env);
    const auto slot = [](const char *id, const char *label, const char *icon,
                          const char *verb) {
        return Slot {QString::fromLatin1(id), QString::fromLatin1(label),
            QString::fromLatin1(icon), powerCommand(QString::fromLatin1(verb))};
    };
    return {
        slot("lock", "Lock", "system-lock-screen", "lock"),
        slot("screenoff", "Screen off", "video-display", "screen-off"),
        slot("suspend", "Suspend", "system-suspend", "suspend"),
        slot("shutdown", "Shut down", "system-shutdown", "shutdown"),
        slot("reboot", "Restart", "system-reboot", "reboot"),
        slot("logout", "Log out", "system-log-out", "logout"),
    };
}

// The Workspaces ring's center when it opens on its own: every workspace.
inline Slot workspaceCenter()
{
    return {QStringLiteral("overview"), QStringLiteral("Overview"),
        QStringLiteral("view-grid"),
        workspaceCommand(QStringLiteral("overview"))};
}

// The Window switcher's center when it opens on its own (a hold, an app's
// ring): every window of this workspace, side by side.
inline Slot openWindowsCenter()
{
    return {QStringLiteral("windows"), QStringLiteral("All windows"),
        QStringLiteral("view-multiple-objects"),
        workspaceCommand(QStringLiteral("windows"))};
}

// The Workspaces ring, clockwise from 12 o'clock: the overview on top, the
// workspace to each side, taking the window along on the upper diagonals,
// the windows of this workspace at the bottom, then a new workspace and the
// desktop.
inline QVector<Slot> workspaceRing(const Environment &env)
{
    const auto slot = [](const char *id, const char *label, const QString &icon,
                          const char *verb) {
        return Slot {QString::fromLatin1(id), QString::fromLatin1(label), icon,
            workspaceCommand(QString::fromLatin1(verb))};
    };
    const auto icon
        = [](const char *name) { return QString::fromLatin1(name); };
    return {
        slot("overview", "Overview", icon("view-grid"), "overview"),
        slot("moveright", "Move right", icon("window-next"), "move-right"),
        slot("right", "Right", icon("go-next"), "right"),
        slot("new", "New", icon("list-add"), "new"),
        slot("windows", "Windows", icon("view-multiple-objects"), "windows"),
        // A flat monitor: Papirus' user-desktop is a coloured folder.
        slot("desktop", "Desktop",
            firstIcon(env,
                {QStringLiteral("computer-symbolic"),
                    QStringLiteral("user-desktop-symbolic"),
                    QStringLiteral("user-desktop")}),
            "desktop"),
        slot("left", "Left", icon("go-previous"), "left"),
        slot("moveleft", "Move left", icon("window-previous"), "move-left"),
    };
}

// A ring that ships built in, used while config.ini has no [radial:<id>] of
// its own: "media" (Media controls), "screenshot", "window", "power" and
// "workspaces". Returns false for any other id. style is "media" for the
// media ring, "" otherwise.
inline bool builtinSubRing(const QString &id, const Environment &env,
    Slot *center, QVector<Slot> *segments, QString *style)
{
    if (id == QLatin1String(kMediaRing)) {
        *center = mediaCenter();
        *segments = mediaRing(env);
        *style = QString::fromLatin1(kMediaStyle);
        return true;
    }
    if (id == QLatin1String(kScreenshotRing)) {
        *center = screenshotCenter();
        *segments = screenshotRing(env);
        style->clear();
        return true;
    }
    if (id == QLatin1String(kWindowRing)) {
        *center = windowCenter(env);
        *segments = windowRing(env);
        style->clear();
        return true;
    }
    if (id == QLatin1String(kPowerRing)) {
        *center = powerCenter();
        *segments = powerRing(env);
        style->clear();
        return true;
    }
    if (id == QLatin1String(kWorkspaceRing)) {
        *center = workspaceCenter();
        *segments = workspaceRing(env);
        style->clear();
        return true;
    }
    if (id == QLatin1String(kOpenWindowsRing)) {
        *center = openWindowsCenter();
        segments->clear(); // the open windows, when it is shown
        *style = QString::fromLatin1(kWindowsStyle);
        return true;
    }
    return false;
}

inline bool isBuiltinSubRing(const QString &id)
{
    return id == QLatin1String(kMediaRing)
        || id == QLatin1String(kScreenshotRing)
        || id == QLatin1String(kWindowRing) || id == QLatin1String(kPowerRing)
        || id == QLatin1String(kWorkspaceRing)
        || id == QLatin1String(kOpenWindowsRing);
}

// argv as one config.ini "command" string that QProcess::splitCommand turns
// back into the same argv (double quotes around an argument with spaces; a
// literal quote inside one is written as three).
inline QString joinCommand(const QStringList &argv)
{
    QStringList parts;
    for (QString arg : argv) {
        if (arg.isEmpty() || arg.contains(QLatin1Char(' '))
            || arg.contains(QLatin1Char('\t'))
            || arg.contains(QLatin1Char('"'))) {
            arg.replace(QLatin1String("\""), QLatin1String("\"\"\""));
            arg = QLatin1Char('"') + arg + QLatin1Char('"');
        }
        parts << arg;
    }
    return parts.join(QLatin1Char(' '));
}

} // namespace mx4::defaults

#endif // MX4_DESKTOPDEFAULTS_H
