#ifndef MX4_MENUCONFIG_H
#define MX4_MENUCONFIG_H

#include <QObject>
#include <QString>
#include <QStringList>
#include <QVector>

namespace mx4 {

class RawIni;

/**
 * One radial slot (or the center hub). actionType selects how the item acts:
 *   "command" -> launch argv with QProcess (no shell, injection-free);
 *   "submenu" -> open the nested menu named submenuId (drill down a ring);
 *   "back"    -> return to the parent menu (the center of any sub-ring);
 *   "window"  -> bring the open window windowId forward (Window switcher);
 *   "noop"    -> do nothing (an empty/placeholder slot).
 * A command that runs the mx4-media helper also carries its mediaVerb
 * ("next", "volume-up", ...): a media ring runs those inside the overlay.
 */
struct MenuItem
{
    QString id;             // stable identifier, e.g. "taskmanager"
    QString label;          // human label shown under the segment
    QString iconName;       // freedesktop theme icon name
    QString actionType;     // "command" | "submenu" | "back" | "noop"
    QStringList argv;       // launch argument vector (argv[0] = program)
    QString submenuId;      // for actionType=="submenu": the menu id to open
    QString mediaVerb = {}; // the mx4-media action of a command ("" if none)
    // A submenu slot with "expand = true": a group. Its ring's slots fan out
    // around this ring next to it, instead of replacing this ring.
    bool expand = false;
    // A Window switcher slot: its window, whether the ring was opened over it,
    // and whether it is minimized.
    quint32 windowId = 0;
    bool current = false;
    bool minimized = false;
};

/**
 * Loads the radial menu definition. Reads ~/.config/mx4desktop/config.ini
 * [radial] when present, otherwise yields the desktop-aware built-in default
 * (common/DesktopDefaults.h) whose CENTER action is the auto-detected task
 * manager / system monitor.
 *
 * Config schema (INI), all keys optional:
 *   [radial]
 *   center/label=Task Manager
 *   center/icon=utilities-system-monitor
 *   center/command=gnome-system-monitor
 *   count=6
 *   1/id=launcher
 *   1/label=Launcher
 *   1/icon=system-run
 *   1/command=ulauncher
 *   ...
 * "command" is split with QProcess::splitCommand (quote-aware, NO shell).
 *
 * Nested menus: a slot (or the center) may open another ring instead of
 * launching, via a "submenu" key naming another section's id:
 *   center/submenu=apps          ; center opens [radial:apps]
 *   6/submenu=apps-system        ; slot 6 opens [radial:apps-system]
 * A "submenu" key takes precedence over "command". The overlay shows a "Back"
 * hub at the center of any opened sub-ring, so no Back slot is needed.
 * Adding "6/expand=true" makes slot 6 a group: the submenu's slots fan out
 * around this ring beside slot 6, and this ring stays open.
 *
 * Media rings: "style = media" in a ring's section makes it a media ring (the
 * playing track, a volume gauge, media actions that keep the ring open). Like
 * every sub-ring, its hub goes back. "submenu = media" opens [radial:media], or
 * the built-in Media controls ring when that section is absent; likewise
 * "screenshot" and "window" and their built-in rings
 * (defaults::builtinSubRing).
 *
 * Window switcher rings: "style = windows" (the built-in "open-windows" ring)
 * fills the ring, each time it loads, with the windows open on this workspace
 * and the pointer's monitor; only its center comes from the config.
 */
class MenuConfig
{
public:
    // menuId selects the config section: "default" -> [radial]; any other id
    // -> [radial:<id>], falling back to [radial] then the built-in default.
    explicit MenuConfig(const QString &menuId = QStringLiteral("default"));

    // The id this config was loaded for ("default", "apps", ...). Used by the
    // controller to track the nav stack when drilling into submenus.
    QString menuId() const { return m_menuId; }

    // The center hub action (default = task manager).
    const MenuItem &center() const { return m_center; }

    // The ring segments, in clockwise order starting at 12 o'clock.
    const QVector<MenuItem> &segments() const { return m_segments; }

    // The ring's "style" key ("", "media" or "windows").
    QString style() const { return m_style; }
    bool isMediaRing() const;
    bool isWindowsRing() const;

    // Absolute path of the shared config file (may not exist).
    static QString configPath();

    // First-on-PATH task manager argv for this environment.
    static QStringList detectTaskManager();

private:
    // Returns true if a non-empty [groupName] section was loaded from ini.
    bool loadFromGroup(const RawIni &ini, const QString &groupName);
    void loadFromIniOrDefault();
    void loadBuiltinDefault();
    // A built-in sub-ring (media, screenshot, window) for m_menuId; false if
    // none.
    bool loadBuiltinSubRing();
    // A Window switcher ring: its slots are the open windows.
    void fillWithOpenWindows();

    QString m_menuId;
    QString m_style;
    MenuItem m_center;
    QVector<MenuItem> m_segments;
};

} // namespace mx4

#endif // MX4_MENUCONFIG_H
