// The Window switcher ring ("submenu = open-windows"): which windows it shows,
// the app each one belongs to, and their labels.
//
// Pure logic, with no X11 here, so common/tests/test_open_windows.cpp can run
// it. overlay/src/WindowList.cpp reads the windows from the X server and hands
// them to these functions.

#pragma once

#include "RawIni.h"

#include <QDir>
#include <QDirIterator>
#include <QFileInfo>
#include <QHash>
#include <QPoint>
#include <QRect>
#include <QString>
#include <QStringList>
#include <QVector>

#include <limits>

namespace mx4::openwindows {

// At most this many windows: more would not fit as wedges with a label.
inline constexpr int kMaxWindows = 12;

// _NET_WM_DESKTOP of a window shown on every workspace.
inline constexpr quint32 kAllDesktops = 0xFFFFFFFFu;

// An installed application, from its .desktop file.
struct AppEntry
{
    QString id;      // "org.gnome.SystemMonitor" (no ".desktop")
    QString name;    // in the user's language when the file has it
    QString icon;    // a theme icon name or an absolute path
    QString wmClass; // StartupWMClass
    QString exec;    // the program Exec= runs, e.g. "kitty"
    bool noDisplay = false;
};

// A program in Exec= that only starts another one: it says nothing about
// which app this is.
inline bool isLauncher(const QString &program)
{
    static const QStringList launchers = {QStringLiteral("env"),
        QStringLiteral("flatpak"), QStringLiteral("snap"), QStringLiteral("sh"),
        QStringLiteral("bash"), QStringLiteral("python3"),
        QStringLiteral("python"), QStringLiteral("java"),
        QStringLiteral("gtk-launch"), QStringLiteral("xdg-open"),
        QStringLiteral("pkexec")};
    return launchers.contains(program);
}

// The program an Exec= line runs: "env FOO=1 /usr/bin/kitty -1" -> "kitty".
inline QString execProgram(const QString &exec)
{
    const QStringList words = exec.split(QLatin1Char(' '), Qt::SkipEmptyParts);
    for (QString word : words) {
        word.remove(QLatin1Char('"'));
        if (word == QLatin1String("env") || word.contains(QLatin1Char('='))) {
            continue;
        }
        return QFileInfo(word).fileName().toLower();
    }
    return {};
}

// Read one .desktop file; false when it is not an application.
inline bool parseDesktopEntry(
    const QString &id, const RawIni &ini, const QString &locale, AppEntry *out)
{
    const QString group = QStringLiteral("Desktop Entry");
    const auto get = [&](const QString &key) {
        return ini.value(group, key, QString()).toString().trimmed();
    };
    if (get(QStringLiteral("Type")) != QLatin1String("Application")
        || get(QStringLiteral("Hidden")) == QLatin1String("true")) {
        return false;
    }
    // Name[it_IT], then Name[it], then Name.
    const QString lang = locale.section(QLatin1Char('_'), 0, 0);
    QString name = get(QStringLiteral("Name[") + locale + QLatin1Char(']'));
    if (name.isEmpty()) {
        name = get(QStringLiteral("Name[") + lang + QLatin1Char(']'));
    }
    if (name.isEmpty()) {
        name = get(QStringLiteral("Name"));
    }
    *out = AppEntry {id, name, get(QStringLiteral("Icon")),
        get(QStringLiteral("StartupWMClass")),
        execProgram(get(QStringLiteral("Exec"))),
        get(QStringLiteral("NoDisplay")) == QLatin1String("true")};
    return true;
}

// The installed applications, found by a window's WM_CLASS.
class AppIndex
{
public:
    // Earlier entries win (the user's own files come first), except that an
    // entry shown in the menu beats a hidden one.
    void add(const AppEntry &entry)
    {
        const int index = m_entries.size();
        m_entries.push_back(entry);
        const auto put = [&](QHash<QString, int> &map, const QString &key) {
            if (key.isEmpty()) {
                return;
            }
            const auto it = map.constFind(key);
            if (it == map.constEnd()
                || (m_entries.at(*it).noDisplay && !entry.noDisplay)) {
                map.insert(key, index);
            }
        };
        const QString id = entry.id.toLower();
        put(m_byWmClass, entry.wmClass.toLower());
        put(m_byId, id);
        put(m_byIdTail, id.section(QLatin1Char('.'), -1));
        if (!isLauncher(entry.exec)) {
            put(m_byExec, entry.exec);
        }
    }

    bool isEmpty() const { return m_entries.isEmpty(); }

    // The app a window with this WM_CLASS (instance, class) belongs to, or
    // nullptr. StartupWMClass first, then the file name, then its last part
    // ("org.mozilla.firefox" for "firefox"), then the program it runs. Each
    // tries the instance before the class, as GNOME Shell does: Chromium names
    // its web apps by instance ("chrome-<id>-Default" or "crx_<id>") under the
    // browser's own class, which would otherwise find the browser.
    const AppEntry *find(const QString &instance, const QString &wmClass) const
    {
        const QString keys[] = {instance.toLower(), wmClass.toLower()};
        for (const QHash<QString, int> *map :
            {&m_byWmClass, &m_byId, &m_byIdTail, &m_byExec}) {
            for (const QString &key : keys) {
                if (key.isEmpty()) {
                    continue;
                }
                const auto it = map->constFind(key);
                if (it != map->constEnd()) {
                    return &m_entries.at(*it);
                }
            }
        }
        return nullptr;
    }

private:
    QVector<AppEntry> m_entries;
    QHash<QString, int> m_byWmClass;
    QHash<QString, int> m_byId;
    QHash<QString, int> m_byIdTail;
    QHash<QString, int> m_byExec;
};

// Every application in these "applications" folders (the user's first). A
// file in a subfolder gets the desktop-entry id "subdir-name".
inline AppIndex scanApplications(const QStringList &dirs, const QString &locale)
{
    AppIndex index;
    QStringList seen;
    for (const QString &dir : dirs) {
        const QDir root(dir);
        QDirIterator it(dir, {QStringLiteral("*.desktop")}, QDir::Files,
            QDirIterator::Subdirectories | QDirIterator::FollowSymlinks);
        while (it.hasNext()) {
            const QString path = it.next();
            QString id = root.relativeFilePath(path);
            id.chop(int(sizeof(".desktop")) - 1);
            id.replace(QLatin1Char('/'), QLatin1Char('-'));
            if (seen.contains(id)) {
                continue; // hidden by the user's own copy
            }
            seen << id;
            AppEntry entry;
            if (parseDesktopEntry(id, RawIni::load(path), locale, &entry)) {
                index.add(entry);
            }
        }
    }
    return index;
}

// A window title without the app's name at its end: "Page — Mozilla Firefox"
// -> "Page", "main.py - project - Visual Studio Code" -> "main.py - project".
// The end goes only when it names the app (one of names, e.g. its WM_CLASS).
inline QString trimTitle(const QString &title, const QStringList &names)
{
    static const QString separators[]
        = {QStringLiteral(" — "), QStringLiteral(" – "), QStringLiteral(" - ")};
    int cut = -1;
    int width = 0;
    for (const QString &sep : separators) {
        const int at = title.lastIndexOf(sep);
        if (at > cut) {
            cut = at;
            width = sep.size();
        }
    }
    if (cut <= 0) {
        return title.trimmed();
    }
    const QString tail = title.mid(cut + width).toLower();
    for (const QString &name : names) {
        for (const QString &word :
            name.toLower().split(QLatin1Char(' '), Qt::SkipEmptyParts)) {
            if (word.size() >= 3 && tail.contains(word)) {
                return title.left(cut).trimmed();
            }
        }
    }
    return title.trimmed();
}

// The area (a monitor's work area) holding p, else the nearest one; -1 when
// there are none.
inline int areaFor(const QVector<QRect> &areas, const QPoint &p)
{
    int best = -1;
    qint64 bestDistance = std::numeric_limits<qint64>::max();
    for (int i = 0; i < areas.size(); ++i) {
        const QRect &a = areas.at(i);
        if (a.contains(p)) {
            return i;
        }
        const qint64 dx = qMax(qMax(a.left() - p.x(), p.x() - a.right()), 0);
        const qint64 dy = qMax(qMax(a.top() - p.y(), p.y() - a.bottom()), 0);
        const qint64 distance = dx * dx + dy * dy;
        if (distance < bestDistance) {
            best = i;
            bestDistance = distance;
        }
    }
    return best;
}

// A window as the X server describes it.
struct Candidate
{
    QString instance; // WM_CLASS
    QString wmClass;
    quint32 desktop = 0; // _NET_WM_DESKTOP (kAllDesktops: every one)
    QPoint center;       // in root-window coordinates
    bool taskbar = true; // a normal (or dialog) window, not skipped by
                         // the taskbar, not transient for another one
    int stackRank = 0;   // 0 = bottom of the stacking order
};

// Which windows the ring shows, as indices into windows (in their order, the
// taskbar's): those on desktop and on the pointer's monitor. With more than
// max, the ones on top of the stack are kept.
inline QVector<int> pick(const QVector<Candidate> &windows, quint32 desktop,
    const QVector<QRect> &areas, const QPoint &pointer, int max = kMaxWindows)
{
    const int here = areaFor(areas, pointer);
    QVector<int> kept;
    for (int i = 0; i < windows.size(); ++i) {
        const Candidate &w = windows.at(i);
        if (!w.taskbar || (w.desktop != desktop && w.desktop != kAllDesktops)) {
            continue;
        }
        if (here >= 0 && areaFor(areas, w.center) != here) {
            continue;
        }
        kept << i;
    }
    while (kept.size() > max) {
        int lowest = 0;
        for (int k = 1; k < kept.size(); ++k) {
            if (windows.at(kept.at(k)).stackRank
                < windows.at(kept.at(lowest)).stackRank) {
                lowest = k;
            }
        }
        kept.removeAt(lowest);
    }
    return kept;
}

// One label per window: the app's name, or, for an app with several windows
// here, each window's own title (without the app's name).
inline QStringList labels(const QStringList &appNames,
    const QStringList &titles, const QVector<QStringList> &names)
{
    QStringList out;
    for (int i = 0; i < appNames.size(); ++i) {
        const QString &app = appNames.at(i);
        const QString title = trimTitle(titles.value(i), names.value(i));
        out << ((appNames.count(app) > 1 || app.isEmpty()) && !title.isEmpty()
                ? title
                : app);
    }
    return out;
}

} // namespace mx4::openwindows
