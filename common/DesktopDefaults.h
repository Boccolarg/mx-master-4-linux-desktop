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

// One ring slot. An empty argv means "does nothing" (a placeholder slot).
struct Slot
{
    QString id;
    QString label;
    QString icon;
    QStringList argv;
};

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

inline QStringList nextDesktop(const Environment &env)
{
    QVector<QStringList> candidates;
    if (env.desktop == Desktop::Cinnamon) {
        candidates << QStringList {QStringLiteral("dbus-send"),
            QStringLiteral("--session"), QStringLiteral("--type=method_call"),
            QStringLiteral("--dest=org.Cinnamon"),
            QStringLiteral("/org/Cinnamon"),
            QStringLiteral("org.Cinnamon.switchWorkspaceRight")};
    }
    const QStringList kwin = {QStringLiteral("org.kde.KWin"),
        QStringLiteral("/KWin"), QStringLiteral("nextDesktop")};
    if (env.desktop == Desktop::Plasma) {
        candidates << (QStringList {QStringLiteral("qdbus6")} + kwin)
                   << (QStringList {QStringLiteral("qdbus")} + kwin);
    }
    // Any EWMH window manager on X11.
    candidates << QStringList {QStringLiteral("xdotool"),
        QStringLiteral("set_desktop"), QStringLiteral("--relative"),
        QStringLiteral("1")};
    // Well-formed even when nothing fits: the start fails and is logged.
    return firstInstalled(
        env, candidates, QStringList {QStringLiteral("qdbus6")} + kwin);
}

inline QStringList lockScreen(const Environment &env)
{
    QVector<QStringList> candidates;
    if (env.desktop == Desktop::Cinnamon) {
        candidates << QStringList {
            QStringLiteral("cinnamon-screensaver-command"),
            QStringLiteral("--lock")};
    }
    return firstInstalled(env, candidates,
        {QStringLiteral("loginctl"), QStringLiteral("lock-session")});
}

inline QStringList playPause(const Environment &env)
{
    // mx4-playpause ships with this project and needs nothing else.
    return firstInstalled(env, {{QStringLiteral("mx4-playpause")}},
        {QStringLiteral("playerctl"), QStringLiteral("play-pause")});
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
    const bool cinnamon = env.desktop == Desktop::Cinnamon;
    return {
        {QStringLiteral("appmenu"), QStringLiteral("Applications"),
            firstIcon(env,
                {QStringLiteral("applications-all"),
                    QStringLiteral("app-launcher"),
                    QStringLiteral("view-app-grid-symbolic"),
                    QStringLiteral("system-run")}),
            appLauncher(env)},
        {QStringLiteral("switchdesktop"),
            cinnamon ? QStringLiteral("Next Workspace")
                     : QStringLiteral("Next Desktop"),
            firstIcon(env,
                {QStringLiteral("virtual-desktops"),
                    QStringLiteral("workspace-switcher"),
                    QStringLiteral("user-desktop")}),
            nextDesktop(env)},
        {QStringLiteral("playpause"), QStringLiteral("Play / Pause"),
            QStringLiteral("media-playback-start"), playPause(env)},
        {QStringLiteral("lock"), QStringLiteral("Lock Screen"),
            QStringLiteral("system-lock-screen"), lockScreen(env)},
        {QStringLiteral("terminal"), QStringLiteral("Terminal"),
            QStringLiteral("utilities-terminal"), terminal(env)},
        {QStringLiteral("custom"), QStringLiteral("Custom"),
            QStringLiteral("application-x-executable"), {}},
    };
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
