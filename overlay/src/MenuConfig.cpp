#include "MenuConfig.h"

#include "DesktopDefaults.h"
#include "RawIni.h"
#include "WindowList.h"

#include <QDir>
#include <QFileInfo>
#include <QProcess>
#include <QStandardPaths>

namespace mx4 {

namespace {

// Quote-aware split with NO shell semantics. Empty/garbage yields {}.
QStringList splitCommand(const QString &command)
{
    const QString trimmed = command.trimmed();
    if (trimmed.isEmpty()) {
        return {};
    }
    return QProcess::splitCommand(trimmed);
}

// A command item made from a built-in slot (or a submenu, when it has one).
MenuItem itemFromSlot(const defaults::Slot &slot)
{
    MenuItem item {slot.id, slot.label, slot.icon,
        slot.argv.isEmpty() ? QStringLiteral("noop")
                            : QStringLiteral("command"),
        slot.argv};
    if (!slot.submenu.isEmpty()) {
        item.actionType = QStringLiteral("submenu");
        item.submenuId = slot.submenu;
        item.argv = {};
    }
    item.mediaVerb = defaults::mediaVerb(item.argv);
    return item;
}

} // namespace

bool MenuConfig::isMediaRing() const
{
    return m_style == QLatin1String(defaults::kMediaStyle);
}

bool MenuConfig::isWindowsRing() const
{
    return m_style == QLatin1String(defaults::kWindowsStyle);
}

MenuConfig::MenuConfig(const QString &menuId)
    : m_menuId(menuId)
{
    loadFromIniOrDefault();
    if (isWindowsRing()) {
        fillWithOpenWindows();
    }
}

void MenuConfig::fillWithOpenWindows()
{
    m_segments.clear();
    for (const windowlist::OpenWindow &w : windowlist::windowsHere()) {
        MenuItem item {QStringLiteral("window-%1").arg(w.id), w.label, w.icon,
            QStringLiteral("window"), {}};
        item.windowId = w.id;
        item.current = w.current;
        item.minimized = w.minimized;
        m_segments.push_back(item);
    }
}

QString MenuConfig::configPath()
{
    // Honour XDG_CONFIG_HOME via QStandardPaths; the daemon and the KCM write
    // the same file, so we never hardcode ~/.config.
    const QString base =
        QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation);
    return QDir(base).filePath(QStringLiteral("mx4desktop/config.ini"));
}

QStringList MenuConfig::detectTaskManager()
{
    // Same choice as the settings window and the daemon (config.py): the
    // running desktop's own monitor first (see common/DesktopDefaults.h).
    return defaults::taskManager(defaults::Environment {});
}

void MenuConfig::loadBuiltinDefault()
{
    // Desktop-aware and shared with the settings window, so the editor opens
    // on the same ring (see common/DesktopDefaults.h). The first slot is the
    // desktop's application menu or launcher, so the ring always includes it.
    const defaults::Environment env;
    m_style.clear();
    m_center = itemFromSlot(defaults::taskManagerCenter(env));
    m_segments.clear();
    for (const defaults::Slot &slot : defaults::builtinRing(env)) {
        m_segments.push_back(itemFromSlot(slot));
    }
}

bool MenuConfig::loadBuiltinSubRing()
{
    const defaults::Environment env;
    defaults::Slot center;
    QVector<defaults::Slot> segments;
    if (!defaults::builtinSubRing(
            m_menuId, env, &center, &segments, &m_style)) {
        return false;
    }
    m_center = itemFromSlot(center);
    m_segments.clear();
    for (const defaults::Slot &slot : segments) {
        m_segments.push_back(itemFromSlot(slot));
    }
    return true;
}

bool MenuConfig::loadFromGroup(const RawIni &ini, const QString &groupName)
{
    // If the group is absent or empty, treat it as "not present".
    if (!ini.hasKeys(groupName)) {
        return false;
    }
    // Values are read verbatim (configparser semantics), so quotes reach
    // splitCommand intact and commas / ';' are ordinary characters.
    const auto value = [&](const QString &key, const QVariant &fallback = QVariant()) {
        return ini.value(groupName, key, fallback);
    };
    const int count = value(QStringLiteral("count"), 0).toInt();
    // [radial:media] is a media ring, and [radial:open-windows] a Window
    // switcher, unless its "style" key says otherwise.
    QString defaultStyle;
    if (m_menuId == QLatin1String(defaults::kMediaRing)) {
        defaultStyle = QString::fromLatin1(defaults::kMediaStyle);
    } else if (m_menuId == QLatin1String(defaults::kOpenWindowsRing)) {
        defaultStyle = QString::fromLatin1(defaults::kWindowsStyle);
    }
    m_style = value(QStringLiteral("style"), defaultStyle)
                  .toString()
                  .trimmed()
                  .toLower();

    // Center: defaults to auto-detected task manager so the contract
    // (center == task manager) holds even if config omits the center. A
    // "center/submenu" key turns the center into a drill-down instead.
    const QStringList defaultTaskMgr = detectTaskManager();
    const QString centerSubmenu =
        value(QStringLiteral("center/submenu")).toString().trimmed();
    const QString centerCmd =
        value(QStringLiteral("center/command")).toString();
    m_center = MenuItem{
        QStringLiteral("center"),
        value(QStringLiteral("center/label"),
                  QStringLiteral("Task Manager")).toString(),
        value(QStringLiteral("center/icon"),
                  QStringLiteral("utilities-system-monitor")).toString(),
        QStringLiteral("command"),
        centerCmd.isEmpty() ? defaultTaskMgr : splitCommand(centerCmd),
    };
    if (!centerSubmenu.isEmpty()) {
        m_center.actionType = QStringLiteral("submenu");
        m_center.submenuId = centerSubmenu;
        m_center.argv = {};
    }
    m_center.mediaVerb = defaults::mediaVerb(m_center.argv);

    m_segments.clear();
    for (int i = 1; i <= count; ++i) {
        const QString p = QString::number(i) + QLatin1Char('/');
        const QString cmd = value(p + QStringLiteral("command")).toString();
        const QString sub =
            value(p + QStringLiteral("submenu")).toString().trimmed();
        MenuItem item{
            value(p + QStringLiteral("id"),
                      QStringLiteral("slot%1").arg(i)).toString(),
            value(p + QStringLiteral("label"),
                      QStringLiteral("Slot %1").arg(i)).toString(),
            value(p + QStringLiteral("icon"),
                      QStringLiteral("application-x-executable")).toString(),
            cmd.isEmpty() ? QStringLiteral("noop") : QStringLiteral("command"),
            splitCommand(cmd),
        };
        // A "submenu" key turns this slot into a drill-down (wins over
        // command), or, with "expand = true", into a group that fans out around
        // the ring.
        if (!sub.isEmpty()) {
            item.actionType = QStringLiteral("submenu");
            item.submenuId = sub;
            item.argv = {};
            const QString expand = value(p + QStringLiteral("expand"))
                                       .toString()
                                       .trimmed()
                                       .toLower();
            item.expand = expand == QLatin1String("true")
                || expand == QLatin1String("1")
                || expand == QLatin1String("yes")
                || expand == QLatin1String("on");
        }
        item.mediaVerb = defaults::mediaVerb(item.argv);
        m_segments.push_back(item);
    }

    if (m_segments.isEmpty() && !isWindowsRing()) {
        // Config had a center but no segments: keep the default ring so the
        // menu is still useful. (A Window switcher is filled when shown.)
        const MenuItem keepCenter = m_center;
        const QString keepStyle = m_style;
        if (!loadBuiltinSubRing()) {
            loadBuiltinDefault();
        }
        m_center = keepCenter;
        m_style = keepStyle;
    }
    return true;
}

void MenuConfig::loadFromIniOrDefault()
{
    const QString path = configPath();
    if (!QFileInfo::exists(path)) {
        if (!loadBuiltinSubRing()) {
            loadBuiltinDefault();
        }
        return;
    }

    const RawIni ini = RawIni::load(path);

    // A non-"default" menu id selects [radial:<id>] first; "default" (or a
    // missing per-id section) falls back to [radial], then the built-in
    // default. The built-in sub-rings (media, screenshot, window) are used for
    // their ids while the config has no section of its own for them
    // (defaults::builtinSubRing).
    if (!m_menuId.isEmpty() && m_menuId != QLatin1String("default")) {
        const QString idGroup =
            QStringLiteral("radial:") + m_menuId;
        if (loadFromGroup(ini, idGroup)) {
            return;
        }
        if (loadBuiltinSubRing()) {
            return;
        }
    }

    if (loadFromGroup(ini, QStringLiteral("radial"))) {
        return;
    }

    loadBuiltinDefault();
}

} // namespace mx4
