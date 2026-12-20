// Unit test for common/OpenWindows.h: which windows the Window switcher ring
// shows, the app each belongs to, and their labels.
//
// Build and run (from the repository root):
//   g++ -std=c++17 -fPIC common/tests/test_open_windows.cpp -I common
//       $(pkg-config --cflags --libs Qt6Core) -o /tmp/test_open_windows
//   /tmp/test_open_windows

#include "OpenWindows.h"

#include <QFile>
#include <QTemporaryDir>

#include <cstdio>

namespace {
int failures = 0;

void check(const char *what, const QString &got, const QString &want)
{
    if (got != want) {
        std::fprintf(stderr, "FAIL %s\n  got:  %s\n  want: %s\n", what,
            qPrintable(got), qPrintable(want));
        ++failures;
    }
}

QString join(const QVector<int> &list)
{
    QStringList parts;
    for (int i : list) {
        parts << QString::number(i);
    }
    return parts.join(QLatin1Char(','));
}

void write(const QString &path, const QByteArray &text)
{
    QDir().mkpath(QFileInfo(path).path());
    QFile f(path);
    if (!f.open(QIODevice::WriteOnly)) {
        std::fprintf(stderr, "cannot write %s\n", qPrintable(path));
        ++failures;
        return;
    }
    f.write(text);
}

QString nameOf(const mx4::openwindows::AppIndex &index, const char *instance,
    const char *wmClass)
{
    const mx4::openwindows::AppEntry *app = index.find(
        QString::fromLatin1(instance), QString::fromLatin1(wmClass));
    return app ? app->name : QStringLiteral("(none)");
}
} // namespace

int main()
{
    using namespace mx4::openwindows;

    // --- the app behind a window --------------------------------------------
    QTemporaryDir tmp;
    const QString user = tmp.path() + QStringLiteral("/user");
    const QString system = tmp.path() + QStringLiteral("/system");
    write(system + QStringLiteral("/firefox.desktop"),
        "[Desktop Entry]\nType=Application\nName=Firefox Web Browser\n"
        "Name[it]=Browser web Firefox\nIcon=firefox\nExec=firefox %u\n"
        "[Desktop Action new-window]\nName=New Window\nExec=firefox "
        "-new-window\n");
    write(system + QStringLiteral("/org.gnome.SystemMonitor.desktop"),
        "[Desktop Entry]\nType=Application\nName=System Monitor\n"
        "Name[it]=Monitor di sistema\nIcon=org.gnome.SystemMonitor\n"
        "Exec=gnome-system-monitor\nStartupWMClass=gnome-system-monitor\n");
    write(system + QStringLiteral("/io.missioncenter.MissionCenter.desktop"),
        "[Desktop Entry]\nType=Application\nName=Mission Center\n"
        "Icon=io.missioncenter.MissionCenter\n"
        "Exec=/usr/bin/flatpak run io.missioncenter.MissionCenter\n");
    write(system + QStringLiteral("/kitty.desktop"),
        "[Desktop Entry]\nType=Application\nName=kitty (system)\nExec=kitty\n");
    write(user + QStringLiteral("/kitty.desktop"),
        "[Desktop Entry]\nType=Application\nName=kitty\nIcon=kitty\n"
        "Exec=/home/u/.local/kitty.app/bin/kitty\n");
    write(system + QStringLiteral("/kitty-open.desktop"),
        "[Desktop Entry]\nType=Application\nName=kitty URL Launcher\n"
        "NoDisplay=true\nExec=kitty +open %U\n");
    write(system + QStringLiteral("/kde4/dolphin.desktop"),
        "[Desktop Entry]\nType=Application\nName=Dolphin\nExec=dolphin\n");
    // Chromium and two of its web apps, as Chromium writes them.
    write(system + QStringLiteral("/chromium-browser.desktop"),
        "[Desktop Entry]\nType=Application\nName=Chromium Web Browser\n"
        "Icon=chromium\nExec=chromium-browser %U\nStartupWMClass=chromium\n");
    write(user + QStringLiteral("/chrome-hnpf-Default.desktop"),
        "[Desktop Entry]\nType=Application\nName=WhatsApp Web\n"
        "Icon=chrome-hnpf-Default\nStartupWMClass=crx_hnpf\n"
        "Exec=/usr/bin/chromium-browser --profile-directory=Default "
        "--app-id=hnpf\n");
    write(user + QStringLiteral("/chrome-cifh-Default.desktop"),
        "[Desktop Entry]\nType=Application\nName=Microsoft Teams (PWA)\n"
        "Icon=/home/u/.local/share/icons/hicolor/512x512/apps/cifh.png\n"
        "StartupWMClass=crx_cifh\n"
        "Exec=/usr/bin/chromium-browser --profile-directory=Default "
        "--app-id=cifh\n");
    write(system + QStringLiteral("/hidden.desktop"),
        "[Desktop Entry]\nType=Application\nName=Gone\nHidden=true\n"
        "StartupWMClass=gone\n");
    write(system + QStringLiteral("/link.desktop"),
        "[Desktop Entry]\nType=Link\nName=A link\nURL=https://example.com\n");

    const AppIndex index
        = scanApplications({user, system}, QStringLiteral("it_IT"));
    check("Name[it] by the file name", nameOf(index, "Navigator", "firefox"),
        QStringLiteral("Browser web Firefox"));
    check("StartupWMClass",
        nameOf(index, "gnome-system-monitor", "Gnome-system-monitor"),
        QStringLiteral("Monitor di sistema"));
    check("the file name's last part",
        nameOf(index, "missioncenter", "io.missioncenter.MissionCenter"),
        QStringLiteral("Mission Center"));
    check("the user's file wins", nameOf(index, "kitty", "kitty"),
        QStringLiteral("kitty"));
    check("a subfolder", nameOf(index, "dolphin", "dolphin"),
        QStringLiteral("Dolphin"));
    check("not hidden ones", nameOf(index, "gone", "gone"),
        QStringLiteral("(none)"));
    check("unknown", nameOf(index, "xlogo", "XLogo"), QStringLiteral("(none)"));
    // A web app: its instance names it, under the browser's class.
    check("a web app by its file name",
        nameOf(index, "chrome-hnpf-Default", "Chromium-browser"),
        QStringLiteral("WhatsApp Web"));
    check("a web app by StartupWMClass",
        nameOf(index, "crx_cifh", "Chromium-browser"),
        QStringLiteral("Microsoft Teams (PWA)"));
    check("the browser itself",
        nameOf(index, "chromium-browser", "Chromium-browser"),
        QStringLiteral("Chromium Web Browser"));
    check("Exec, past env",
        execProgram(
            QStringLiteral("env GDK_BACKEND=x11 /opt/app/bin/Thing --x")),
        QStringLiteral("thing"));

    // --- titles and labels --------------------------------------------------
    check("the app's name goes",
        trimTitle(QStringLiteral("News — Mozilla Firefox"),
            {QStringLiteral("firefox")}),
        QStringLiteral("News"));
    check("only the last part",
        trimTitle(QStringLiteral("main.py - project - Visual Studio Code"),
            {QStringLiteral("Code")}),
        QStringLiteral("main.py - project"));
    check("a title without the app",
        trimTitle(QStringLiteral("Report - draft"), {QStringLiteral("kitty")}),
        QStringLiteral("Report - draft"));
    check("labels",
        labels({QStringLiteral("Firefox"), QStringLiteral("kitty"),
                   QStringLiteral("Firefox"), QString()},
            {QStringLiteral("News — Mozilla Firefox"), QStringLiteral("~/src"),
                QStringLiteral("Mail — Mozilla Firefox"),
                QStringLiteral("xlogo")},
            {{QStringLiteral("firefox")}, {QStringLiteral("kitty")},
                {QStringLiteral("firefox")}, {}})
            .join(QLatin1Char('|')),
        QStringLiteral("News|kitty|Mail|xlogo"));

    // --- which windows ------------------------------------------------------
    const QVector<QRect> areas
        = {QRect(0, 0, 2560, 1400), QRect(2560, 0, 2048, 1240)};
    check("the pointer's monitor", QString::number(areaFor(areas, {3000, 500})),
        QStringLiteral("1"));
    check("on a panel: the nearest",
        QString::number(areaFor(areas, {100, 1430})), QStringLiteral("0"));
    check(
        "no areas", QString::number(areaFor({}, {1, 1})), QStringLiteral("-1"));

    QVector<Candidate> wins(6);
    wins[0].center = {500, 500};  // here
    wins[1].center = {3000, 600}; // the other monitor
    wins[2].center = {800, 300};  // another workspace
    wins[2].desktop = 1;
    wins[3].center = {900, 900}; // every workspace
    wins[3].desktop = kAllDesktops;
    wins[4].center = {1000, 700}; // a dialog, not on the taskbar
    wins[4].taskbar = false;
    wins[5].center = {2550, 1500}; // off the edge, nearest here
    check("this workspace and monitor", join(pick(wins, 0, areas, {1200, 700})),
        QStringLiteral("0,3,5"));
    check("the other monitor", join(pick(wins, 0, areas, {4000, 100})),
        QStringLiteral("1"));
    check("no work areas: every monitor", join(pick(wins, 0, {}, {1, 1})),
        QStringLiteral("0,1,3,5"));
    wins[0].stackRank = 5;
    wins[3].stackRank = 1;
    wins[5].stackRank = 9;
    check("too many: the top of the stack stays",
        join(pick(wins, 0, areas, {1200, 700}, 2)), QStringLiteral("0,5"));

    if (failures) {
        std::fprintf(stderr, "%d failure(s)\n", failures);
        return 1;
    }
    std::printf("test_open_windows: all passed\n");
    return 0;
}
