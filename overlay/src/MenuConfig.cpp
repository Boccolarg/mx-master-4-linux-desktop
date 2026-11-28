#include "MenuConfig.h"

#include "DesktopDefaults.h"
#include "RawIni.h"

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

} // namespace

MenuConfig::MenuConfig(const QString &menuId)
    : m_menuId(menuId)
{
    loadFromIniOrDefault();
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
    const defaults::Slot center = defaults::taskManagerCenter(env);
    m_center = MenuItem {center.id, center.label, center.icon,
        QStringLiteral("command"), center.argv};
    m_segments.clear();
    for (const defaults::Slot &slot : defaults::builtinRing(env)) {
        m_segments.push_back(MenuItem {slot.id, slot.label, slot.icon,
            slot.argv.isEmpty() ? QStringLiteral("noop")
                                : QStringLiteral("command"),
            slot.argv});
    }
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
        // A "submenu" key turns this slot into a drill-down (wins over command).
        if (!sub.isEmpty()) {
            item.actionType = QStringLiteral("submenu");
            item.submenuId = sub;
            item.argv = {};
        }
        m_segments.push_back(item);
    }

    if (m_segments.isEmpty()) {
        // Config had a center but no segments: keep the default ring so the
        // menu is still useful.
        const MenuItem keepCenter = m_center;
        loadBuiltinDefault();
        m_center = keepCenter;
    }
    return true;
}

void MenuConfig::loadFromIniOrDefault()
{
    const QString path = configPath();
    if (!QFileInfo::exists(path)) {
        loadBuiltinDefault();
        return;
    }

    const RawIni ini = RawIni::load(path);

    // A non-"default" menu id selects [radial:<id>] first; "default" (or a
    // missing per-id section) falls back to [radial], then the built-in default.
    if (!m_menuId.isEmpty() && m_menuId != QLatin1String("default")) {
        const QString idGroup =
            QStringLiteral("radial:") + m_menuId;
        if (loadFromGroup(ini, idGroup)) {
            return;
        }
    }

    if (loadFromGroup(ini, QStringLiteral("radial"))) {
        return;
    }

    loadBuiltinDefault();
}

} // namespace mx4
