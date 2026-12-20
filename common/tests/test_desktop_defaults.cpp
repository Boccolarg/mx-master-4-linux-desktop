// Unit test for common/DesktopDefaults.h: the built-in ring each desktop gets,
// with the installed programs and theme icons faked.
//
// Build and run (from the repository root):
//   g++ -std=c++17 -fPIC common/tests/test_desktop_defaults.cpp -I common
//       $(pkg-config --cflags --libs Qt6Gui) -o /tmp/test_desktop_defaults
//   /tmp/test_desktop_defaults

#include "DesktopDefaults.h"

#include <cstdio>
#include <QCoreApplication>
#include <QProcess>
#include <QSet>

namespace {
int failures = 0;

void check(const QString &what, const QString &got, const QString &want)
{
    if (got != want) {
        std::fprintf(stderr, "FAIL %s\n  got:  [%s]\n  want: [%s]\n",
            qPrintable(what), qPrintable(got), qPrintable(want));
        ++failures;
    }
}

using namespace mx4::defaults;

Environment fakeEnv(Desktop desktop, const QSet<QString> &programs,
    const QSet<QString> &icons = {})
{
    Environment env;
    env.desktop = desktop;
    env.hasProgram
        = [programs](const QString &name) { return programs.contains(name); };
    env.hasIcon = [icons](const QString &name) { return icons.contains(name); };
    return env;
}

QString slotCommand(const QVector<Slot> &ring, const QString &id)
{
    for (const Slot &slot : ring) {
        if (slot.id == id) {
            return slot.argv.join(QLatin1Char(' '));
        }
    }
    return QStringLiteral("<missing>");
}

QString slotField(
    const QVector<Slot> &ring, const QString &id, QString Slot::*field)
{
    for (const Slot &slot : ring) {
        if (slot.id == id) {
            return slot.*field;
        }
    }
    return QStringLiteral("<missing>");
}
} // namespace

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);

    // Desktop detection.
    check("xdg X-Cinnamon",
        QString::number(int(desktopFromNames("X-Cinnamon"))),
        QString::number(int(Desktop::Cinnamon)));
    check("xdg KDE", QString::number(int(desktopFromNames("KDE"))),
        QString::number(int(Desktop::Plasma)));
    check("xdg LXQt", QString::number(int(desktopFromNames("LXQt"))),
        QString::number(int(Desktop::LXQt)));
    check("xdg list", QString::number(int(desktopFromNames("ubuntu:GNOME"))),
        QString::number(int(Desktop::Other)));
    check("session fallback",
        QString::number(int(desktopFromNames("", "cinnamon"))),
        QString::number(int(Desktop::Cinnamon)));

    // A Linux Mint Cinnamon install, with the KDE monitor also present.
    const QSet<QString> mint
        = {"xdotool", "dbus-send", "cinnamon-screensaver-command",
            "x-terminal-emulator", "gnome-terminal", "gnome-system-monitor",
            "plasma-systemmonitor", "ulauncher", "playerctl"};
    const Environment cinnamon = fakeEnv(
        Desktop::Cinnamon, mint, {"app-launcher", "workspace-switcher"});
    const QVector<Slot> cRing = builtinRing(cinnamon);
    check("cinnamon task manager", taskManager(cinnamon).join(' '),
        "gnome-system-monitor");
    check("cinnamon menu", slotCommand(cRing, "appmenu"), "xdotool key super");
    check("workspaces slot opens the workspaces ring",
        slotField(cRing, "workspaces", &Slot::submenu), "workspaces");
    check("power slot opens the power ring",
        slotField(cRing, "power", &Slot::submenu), "power");
    QStringList mainIds;
    for (const Slot &slot : cRing) {
        mainIds << slot.id;
    }
    check("main ring order", mainIds.join(' '),
        "appmenu workspaces media screenshot window power terminal custom");
    check("cinnamon terminal", slotCommand(cRing, "terminal"),
        "x-terminal-emulator");
    check("media slot opens the media ring",
        slotField(cRing, "media", &Slot::submenu), "media");
    check("media slot runs nothing", slotCommand(cRing, "media"), "");
    check("screenshot slot opens the screenshot ring",
        slotField(cRing, "screenshot", &Slot::submenu), "screenshot");
    check("window slot opens the window ring",
        slotField(cRing, "window", &Slot::submenu), "window");
    check("menu icon from theme", slotField(cRing, "appmenu", &Slot::icon),
        "app-launcher");
    check("workspace icon from theme",
        slotField(cRing, "workspaces", &Slot::icon), "workspace-switcher");
    check("custom slot is empty", slotCommand(cRing, "custom"), "");

    // Cinnamon without xdotool: a launcher instead of the menu key.
    QSet<QString> noXdotool = mint;
    noXdotool.remove("xdotool");
    const QVector<Slot> cRing2
        = builtinRing(fakeEnv(Desktop::Cinnamon, noXdotool));
    check("cinnamon no xdotool menu", slotCommand(cRing2, "appmenu"),
        "ulauncher");
    check("unknown icons keep the first name",
        slotField(cRing2, "appmenu", &Slot::icon), "applications-all");

    // Plasma keeps KWin, KRunner and its own monitor, even with GNOME tools
    // around.
    const Environment plasma = fakeEnv(Desktop::Plasma,
        {"qdbus6", "krunner", "konsole", "plasma-systemmonitor",
            "gnome-system-monitor", "xdotool", "playerctl"});
    const QVector<Slot> pRing = builtinRing(plasma);
    check("plasma task manager", taskManager(plasma).join(' '),
        "plasma-systemmonitor");
    check("plasma menu", slotCommand(pRing, "appmenu"), "krunner");
    check("plasma terminal", slotCommand(pRing, "terminal"), "konsole");

    // Another X11 desktop: generic tools.
    const QVector<Slot> oRing
        = builtinRing(fakeEnv(Desktop::Other, {"xdotool", "rofi", "kitty"}));
    check("other launcher", slotCommand(oRing, "appmenu"), "rofi -show drun");
    check("other terminal", slotCommand(oRing, "terminal"), "kitty");

    // Nothing installed: still runnable-shaped commands.
    const QVector<Slot> bare = builtinRing(fakeEnv(Desktop::Other, {}));
    check("bare task manager",
        taskManager(fakeEnv(Desktop::Other, {})).join(' '), "xterm -e htop");
    check("bare menu falls back to a terminal", slotCommand(bare, "appmenu"),
        "xterm");

    // Media actions: what the helper runs, and the built-in Media controls
    // ring.
    check("media verb", mediaVerb({"mx4-media", "volume-up"}), "volume-up");
    check("bare helper plays or pauses",
        mediaVerb({"/home/u/.local/bin/mx4-playpause"}), "play-pause");
    check("old next", mediaVerb({"mx4-playpause", "next"}), "next");
    check("alias prev", mediaVerb({"mx4-media", "prev"}), "previous");
    check("alias toggle", mediaVerb({"mx4-media", "toggle"}), "play-pause");
    check("unknown verb", mediaVerb({"mx4-media", "dance"}), "");
    check("extra argument", mediaVerb({"mx4-media", "next", "now"}), "");
    check("other program", mediaVerb({"playerctl", "next"}), "");
    check("no command", mediaVerb({}), "");
    const QVector<Slot> media
        = mediaRing(fakeEnv(Desktop::Cinnamon, {}, {"go-jump"}));
    QStringList verbs;
    for (const Slot &slot : media) {
        verbs << mediaVerb(slot.argv);
    }
    check("media ring order", verbs.join(' '),
        "play-pause forward next mute raise previous rewind");
    check("media center", mediaVerb(mediaCenter().argv), "play-pause");
    check("player icon from theme", slotField(media, "player", &Slot::icon),
        "go-jump");
    // Every action but the volume steps, which the gauge and the wheel cover.
    QStringList all = verbs;
    all.sort();
    QStringList known = mediaVerbs();
    known.removeAll(QStringLiteral("volume-up"));
    known.removeAll(QStringLiteral("volume-down"));
    known.sort();
    check("media ring uses every other action", all.join(' '), known.join(' '));

    // The built-in Screenshot ring: saves on the right, copies mirrored on
    // the left, every action the helper knows except the timer.
    const QVector<Slot> shots = screenshotRing(fakeEnv(Desktop::Cinnamon, {}));
    QStringList shotVerbs;
    for (const Slot &slot : shots) {
        check("screenshot helper " + slot.id, slot.argv.value(0),
            "mx4-screenshot");
        shotVerbs << slot.argv.value(1);
    }
    check("screenshot ring order", shotVerbs.join(' '),
        "tool area window screen folder screen-copy window-copy area-copy");
    check("screenshot center", screenshotCenter().argv.join(' '),
        "mx4-screenshot area");
    QStringList knownShots = screenshotVerbs();
    knownShots.removeAll(QStringLiteral("timer"));
    knownShots.sort();
    shotVerbs.sort();
    check("screenshot ring covers the actions", shotVerbs.join(' '),
        knownShots.join(' '));

    // The built-in Window ring: placement on the axes, states and close on
    // the diagonals; every action but the halves up and down and the monitor.
    const QVector<Slot> windows = windowRing(fakeEnv(Desktop::Cinnamon, {}));
    QStringList windowActions;
    for (const Slot &slot : windows) {
        check("window helper " + slot.id, slot.argv.value(0), "mx4-window");
        windowActions << slot.argv.value(1);
    }
    check("window ring order", windowActions.join(' '),
        "maximize above tile-right close minimize center tile-left fullscreen");
    check("window center",
        windowCenter(fakeEnv(Desktop::Cinnamon, {})).argv.join(' '),
        "mx4-window maximize");
    check("full-size title-bar icon",
        slotField(windowRing(fakeEnv(
                      Desktop::Cinnamon, {}, {"window-maximize-symbolic"})),
            "maximize", &Slot::icon),
        "window-maximize-symbolic");
    check("plain title-bar icon without a symbolic one",
        slotField(windowRing(fakeEnv(Desktop::Cinnamon, {}, {"window-close"})),
            "close", &Slot::icon),
        "window-close");
    for (const QString &action : windowActions) {
        check("known window action " + action,
            windowVerbs().contains(action) ? "yes" : "no", "yes");
    }

    // The Power ring: Lock on top, pause on the right, end the session on the
    // left, Shut down at the bottom.
    QStringList powerActions;
    for (const Slot &slot : powerRing(fakeEnv(Desktop::Cinnamon, {}))) {
        check("power helper " + slot.id, slot.argv.value(0), "mx4-power");
        check("known power action " + slot.argv.value(1),
            powerVerbs().contains(slot.argv.value(1)) ? "yes" : "no", "yes");
        powerActions << slot.argv.value(1);
    }
    check("power ring order", powerActions.join(' '),
        "lock screen-off suspend shutdown reboot logout");
    check("power center", powerCenter().argv.join(' '), "mx4-power lock");

    // The Workspaces ring: overview on top, switch to the sides, take the
    // window along on the upper diagonals.
    QStringList workspaceActions;
    const QVector<Slot> workspaces
        = workspaceRing(fakeEnv(Desktop::Cinnamon, {}, {"user-desktop"}));
    for (const Slot &slot : workspaces) {
        check(
            "workspace helper " + slot.id, slot.argv.value(0), "mx4-workspace");
        workspaceActions << slot.argv.value(1);
    }
    check("workspace ring order", workspaceActions.join(' '),
        "overview move-right right new windows desktop left move-left");
    QStringList sortedWorkspace = workspaceActions;
    sortedWorkspace.sort();
    QStringList knownWorkspace = workspaceVerbs();
    knownWorkspace.sort();
    check("workspace ring covers the actions", sortedWorkspace.join(' '),
        knownWorkspace.join(' '));
    check("desktop icon falls back to user-desktop",
        slotField(workspaces, "desktop", &Slot::icon), "user-desktop");
    check("flat desktop icon first",
        slotField(workspaceRing(fakeEnv(Desktop::Cinnamon, {},
                      {"computer-symbolic", "user-desktop"})),
            "desktop", &Slot::icon),
        "computer-symbolic");
    check("workspace center", workspaceCenter().argv.join(' '),
        "mx4-workspace overview");

    // Built-in sub-rings by id.
    Slot center;
    QVector<Slot> segments;
    QString style = QStringLiteral("stale");
    const Environment env = fakeEnv(Desktop::Cinnamon, {});
    check("media is built in",
        builtinSubRing("media", env, &center, &segments, &style) ? "yes" : "no",
        "yes");
    check("media style", style, "media");
    check("screenshot is built in",
        builtinSubRing("screenshot", env, &center, &segments, &style) ? "yes"
                                                                      : "no",
        "yes");
    check("screenshot style", style, "");
    check("screenshot ring size", QString::number(segments.size()), "8");
    check("window is built in",
        builtinSubRing("window", env, &center, &segments, &style) ? "yes"
                                                                  : "no",
        "yes");
    check("window center action", center.argv.join(' '), "mx4-window maximize");
    check("window is a sub-ring id", isBuiltinSubRing("window") ? "yes" : "no",
        "yes");
    check("power is built in",
        builtinSubRing("power", env, &center, &segments, &style) ? "yes" : "no",
        "yes");
    check("power ring size", QString::number(segments.size()), "6");
    check("workspaces is built in",
        builtinSubRing("workspaces", env, &center, &segments, &style) ? "yes"
                                                                      : "no",
        "yes");
    check("workspaces center action", center.argv.join(' '),
        "mx4-workspace overview");
    // The Window switcher: no slots of its own (the open windows fill it).
    check("open-windows is built in",
        builtinSubRing("open-windows", env, &center, &segments, &style) ? "yes"
                                                                        : "no",
        "yes");
    check("open-windows has no slots", QString::number(segments.size()), "0");
    check("open-windows style", style, "windows");
    check("open-windows center action", center.argv.join(' '),
        "mx4-workspace windows");
    check("open-windows is a sub-ring id",
        isBuiltinSubRing("open-windows") ? "yes" : "no", "yes");
    check("other ids are not",
        builtinSubRing("vscode", env, &center, &segments, &style) ? "yes"
                                                                  : "no",
        "no");

    // joinCommand round-trips through QProcess::splitCommand.
    const QStringList tricky
        = {"notify-send", "Hello, world", "say \"hi\"", "plain"};
    check("joinCommand round trip",
        QProcess::splitCommand(joinCommand(tricky)).join('|'),
        tricky.join('|'));
    check("joinCommand plain", joinCommand({"dbus-send", "--session"}),
        "dbus-send --session");

    if (failures == 0) {
        std::printf("test_desktop_defaults: all checks passed\n");
        return 0;
    }
    std::fprintf(stderr, "test_desktop_defaults: %d failure(s)\n", failures);
    return 1;
}
