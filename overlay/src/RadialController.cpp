#include "RadialController.h"

#include "DaemonHaptics.h"

#include <QLoggingCategory>
#include <QProcess>
#include <QStandardPaths>
#include <QVariantMap>
#include <QtMath>

Q_LOGGING_CATEGORY(lcRadial, "mx4.radial", QtInfoMsg)

namespace mx4 {

namespace {
// Below this net-slide magnitude (raw sensor units) a flick has no clear
// direction yet, so the center hub stays the target — sliding back toward the
// origin before releasing therefore cancels the pick. The daemon only begins a
// flick well past this, so in practice a segment is highlighted almost at once.
constexpr qreal kFlickMinMag = 120.0;

// When the overlay runs as a systemd service (INVOCATION_ID is set), a plainly
// detached child stays in the service's cgroup, and stopping or restarting the
// service kills it (KillMode=control-group): every app opened from the ring
// would die with the overlay. Launch through `systemd-run --user --scope`
// instead, so each app gets its own scope in app.slice, like a desktop
// launcher. Returns the program + arguments to hand to QProcess::startDetached.
// A slot as QML reads it (Radial.segments / Radial.childSegments).
QVariantMap segmentMap(const MenuItem &item)
{
    QVariantMap m;
    m.insert(QStringLiteral("id"), item.id);
    m.insert(QStringLiteral("label"), item.label);
    m.insert(QStringLiteral("icon"), item.iconName);
    m.insert(QStringLiteral("verb"), item.mediaVerb);
    m.insert(QStringLiteral("group"), item.expand);
    // A slot that opens another ring (drills in), not a group.
    m.insert(QStringLiteral("submenu"),
        item.actionType == QLatin1String("submenu") && !item.expand);
    // A Window switcher slot: the window the ring was opened over, and
    // minimized windows.
    m.insert(QStringLiteral("current"), item.current);
    m.insert(QStringLiteral("minimized"), item.minimized);
    return m;
}

QStringList launchArgv(const QString &program, const QStringList &args)
{
    if (!qEnvironmentVariableIsSet("INVOCATION_ID")) {
        return QStringList{program} + args;
    }
    const QString systemdRun =
        QStandardPaths::findExecutable(QStringLiteral("systemd-run"));
    if (systemdRun.isEmpty()) {
        return QStringList{program} + args;
    }
    return QStringList{systemdRun,
                       QStringLiteral("--user"),
                       QStringLiteral("--scope"),
                       QStringLiteral("--quiet"),
                       QStringLiteral("--collect"),
                       QStringLiteral("--slice=app.slice"),
                       QStringLiteral("--")}
           + QStringList{program} + args;
}
} // namespace

RadialController::RadialController(DaemonHaptics *haptics, QObject *parent)
    : QObject(parent)
    , m_haptics(haptics)
{
    MenuConfig defaultCfg;
    setMenu(defaultCfg);
}

void RadialController::setMenu(const MenuConfig &config)
{
    // Root entry (a fresh Show): reset the nav stack so Back can never escape
    // above the menu we were asked to show.
    m_menuStack.clear();
    m_currentMenuId = config.menuId();
    if (m_flickMode) {
        // A fresh mouse-driven show clears any stale flick state (beginFlick()
        // re-arms it for a flick show, which runs right after this).
        m_flickMode = false;
        emit flickModeChanged();
    }
    applyMenu(config, /*asSubmenu=*/false);
}

void RadialController::applyMenu(const MenuConfig &config, bool asSubmenu)
{
    // In every sub-ring the center hub becomes "Back" (return to the parent);
    // at the root it is the configured center action.
    m_mediaMode = config.isMediaRing();
    m_windowsMode = config.isWindowsRing();
    m_center = asSubmenu
        ? MenuItem {QStringLiteral("back"), QStringLiteral("Back"),
              QStringLiteral("go-previous"), QStringLiteral("back"), {}, {}}
        : config.center();
    m_items = config.segments();
    clearExpansion();

    m_segments.clear();
    m_segments.reserve(m_items.size());
    for (const MenuItem &item : m_items) {
        m_segments.push_back(segmentMap(item));
    }

    m_highlightedIndex = -1;
    m_pointerEngaged = false;
    emit menuChanged();
    emit expansionChanged();
    emit highlightChanged();
}

void RadialController::clearExpansion()
{
    m_expandedIndex = -1;
    m_children.clear();
    m_childSegments.clear();
    m_childHighlighted = -1;
}

void RadialController::toggleExpansion(int index)
{
    if (index < 0 || index >= m_items.size()) {
        return;
    }
    if (index == m_expandedIndex) {
        collapse();
        return;
    }
    const MenuItem &group = m_items.at(index);
    const MenuConfig config(group.submenuId);
    clearExpansion();
    m_expandedIndex = index;
    for (MenuItem child : config.segments()) {
        // A fan holds one level: a group inside it opens its ring instead.
        child.expand = false;
        m_children.push_back(child);
        m_childSegments.push_back(segmentMap(child));
    }
    qCInfo(lcRadial) << "open group" << group.id << "->" << group.submenuId
                     << m_children.size() << "slots";
    if (m_haptics) {
        m_haptics->tick();
    }
    endFlick();
    emit expansionChanged();
    emit highlightChanged();
}

void RadialController::collapse()
{
    if (m_expandedIndex < 0) {
        return;
    }
    qCInfo(lcRadial) << "fold group";
    clearExpansion();
    emit expansionChanged();
    emit highlightChanged();
}

void RadialController::closeHighlighted()
{
    const auto isWindow = [](const MenuItem &item) {
        return item.actionType == QLatin1String("window") && item.windowId != 0;
    };
    // An open fan's slot first, then the ring's.
    if (m_childHighlighted >= 0 && m_childHighlighted < m_children.size()) {
        const MenuItem item = m_children.at(m_childHighlighted);
        if (!isWindow(item)) {
            return;
        }
        qCInfo(lcRadial) << "close window" << item.id << item.label;
        emit windowCloseRequested(item.windowId);
        m_children.removeAt(m_childHighlighted);
        m_childSegments.removeAt(m_childHighlighted);
        m_childHighlighted = -1;
        if (m_haptics) {
            m_haptics->tick();
        }
        if (m_children.isEmpty()) {
            collapse();
            return;
        }
        emit expansionChanged();
        emit highlightChanged();
        return;
    }
    if (m_highlightedIndex < 0 || m_highlightedIndex >= m_items.size()
        || !isWindow(m_items.at(m_highlightedIndex))) {
        return;
    }
    const MenuItem item = m_items.at(m_highlightedIndex);
    qCInfo(lcRadial) << "close window" << item.id << item.label;
    emit windowCloseRequested(item.windowId);
    m_items.removeAt(m_highlightedIndex);
    m_segments.removeAt(m_highlightedIndex);
    m_highlightedIndex = -1;
    if (m_haptics) {
        m_haptics->tick();
    }
    emit menuChanged();
    emit highlightChanged();
}

void RadialController::highlightChild(int index)
{
    if (index < 0 || index >= m_children.size()) {
        return;
    }
    m_pointerEngaged = true;
    const bool changed = index != m_childHighlighted || m_highlightedIndex >= 0;
    m_highlightedIndex = -1;
    m_childHighlighted = index;
    if (changed) {
        if (m_haptics) {
            m_haptics->tick();
        }
        emit highlightChanged();
    }
}

void RadialController::enterSubmenu(const QString &submenuId)
{
    if (submenuId.isEmpty()) {
        return;
    }
    qCInfo(lcRadial) << "enter submenu" << submenuId
                     << "from" << m_currentMenuId;
    m_menuStack.push_back(m_currentMenuId);
    m_currentMenuId = submenuId;
    // A flick that picked this submenu ended with the release.
    endFlick();
    if (m_haptics) {
        m_haptics->tick(); // a light nav tick, not the commit confirm buzz
    }
    applyMenu(MenuConfig(submenuId), /*asSubmenu=*/true);
}

void RadialController::goBack()
{
    if (m_menuStack.isEmpty()) {
        // Already at the root: a Back with nowhere to go just dismisses.
        cancel();
        return;
    }
    const QString parentId = m_menuStack.takeLast();
    qCInfo(lcRadial) << "back to" << parentId;
    m_currentMenuId = parentId;
    if (m_haptics) {
        m_haptics->tick();
    }
    applyMenu(MenuConfig(parentId), /*asSubmenu=*/!m_menuStack.isEmpty());
}

void RadialController::setHighlightedIndex(int idx)
{
    if (m_childHighlighted >= 0) {
        // The main ring takes the highlight back from an open group's fan.
        m_childHighlighted = -1;
        emit highlightChanged();
    }
    if (idx == m_highlightedIndex) {
        return;
    }
    m_highlightedIndex = idx;
    // Tick the motor on every *change* of highlighted segment (debounced in
    // DaemonHaptics). No-op when the daemon is absent.
    if (idx >= 0 && m_haptics) {
        m_haptics->tick();
    }
    emit highlightChanged();
}

void RadialController::highlightFromAngle(qreal deg, qreal radius, qreal deadZone)
{
    m_pointerEngaged = true;
    if (m_childHighlighted >= 0) {
        m_childHighlighted = -1; // back on the main ring (even on the hub)
        emit highlightChanged();
    }
    const int n = m_items.size();
    if (n == 0) {
        setHighlightedIndex(-1);
        return;
    }

    // Inside the dead-zone the center hub is the target (no segment).
    if (radius >= 0.0 && radius < deadZone) {
        setHighlightedIndex(-1);
        emit highlightChanged(); // refresh centerHighlighted
        return;
    }

    // Segments are centered on evenly spaced angles starting at 12 o'clock
    // (0 deg). Map the pointer angle to the nearest segment center.
    qreal a = std::fmod(deg, 360.0);
    if (a < 0.0) {
        a += 360.0;
    }
    const qreal step = 360.0 / n;
    int idx = static_cast<int>(std::lround(a / step)) % n;
    setHighlightedIndex(idx);
}

void RadialController::clearHighlight()
{
    if (m_highlightedIndex < 0 && m_childHighlighted < 0 && !m_pointerEngaged) {
        return;
    }
    m_pointerEngaged = false;
    m_highlightedIndex = -1;
    m_childHighlighted = -1;
    emit highlightChanged();
}

void RadialController::highlightNext()
{
    m_pointerEngaged = true;
    const int n = m_items.size();
    if (n == 0) {
        return;
    }
    const int next = (m_highlightedIndex < 0) ? 0
                                              : (m_highlightedIndex + 1) % n;
    setHighlightedIndex(next);
}

void RadialController::highlightPrev()
{
    m_pointerEngaged = true;
    const int n = m_items.size();
    if (n == 0) {
        return;
    }
    const int prev = (m_highlightedIndex <= 0) ? (n - 1)
                                               : (m_highlightedIndex - 1);
    setHighlightedIndex(prev);
}

void RadialController::launch(const MenuItem &item)
{
    if (item.actionType == QLatin1String("window")) {
        qCInfo(lcRadial) << "switch to window" << item.id << item.label;
        emit windowActivationRequested(item.windowId);
        return;
    }
    if (item.actionType == QLatin1String("noop") || item.argv.isEmpty()) {
        qCDebug(lcRadial) << "no-op action" << item.id;
        return;
    }
    // SECURITY: argv launch only. No shell, no string interpolation, so menu
    // labels/commands can never inject. argv[0] is the program; the rest are
    // literal arguments.
    qCInfo(lcRadial) << "launching" << item.id << item.argv;
    if (!startProgram(item.argv)) {
        qCWarning(lcRadial) << "failed to start" << item.argv.first()
                            << "(not on PATH?) for action" << item.id;
    }
}

bool RadialController::startProgram(const QStringList &argv)
{
    if (argv.isEmpty()) {
        return false;
    }
    const QStringList full = launchArgv(argv.first(), argv.mid(1));
    return QProcess::startDetached(full.first(), full.mid(1));
}

void RadialController::commit()
{
    if (m_childHighlighted >= 0 && m_childHighlighted < m_children.size()) {
        commitItem(m_children.at(m_childHighlighted));
        return;
    }
    const MenuItem chosen =
        (m_highlightedIndex >= 0 && m_highlightedIndex < m_items.size())
            ? m_items.at(m_highlightedIndex)
            : m_center; // press-release with no movement -> center action
    commitItem(chosen);
}

void RadialController::commitItem(const MenuItem &item)
{
    // Navigation actions stay in the overlay (no dismiss, no ActionChosen):
    // a group fans out around the ring, "submenu" drills into a nested ring,
    // "back" returns to the parent.
    if (item.actionType == QLatin1String("submenu") && item.expand) {
        for (int i = 0; i < m_items.size(); ++i) {
            if (m_items.at(i).id == item.id && m_items.at(i).expand) {
                toggleExpansion(i);
                return;
            }
        }
    }
    if (item.actionType == QLatin1String("submenu")) {
        enterSubmenu(item.submenuId);
        return;
    }
    if (item.actionType == QLatin1String("back")) {
        goBack();
        return;
    }
    // Media actions in a media ring run inside the overlay and keep it open,
    // so you can skip several tracks or step the volume in a row. "raise"
    // brings the player forward, so the ring closes after it.
    if (m_mediaMode && !item.mediaVerb.isEmpty()) {
        qCInfo(lcRadial) << "media action" << item.mediaVerb;
        emit mediaActionRequested(item.mediaVerb);
        emit actionChosen(item.id);
        if (item.mediaVerb == QLatin1String("raise")) {
            if (m_haptics) {
                m_haptics->confirm();
            }
            emit dismissRequested();
            return;
        }
        if (m_haptics) {
            m_haptics->tick();
        }
        endFlick();
        return;
    }
    // Terminal actions: confirm tick -> argv-safe launch -> ActionChosen ->
    // dismiss. A "noop" still confirms+dismisses (an intentional empty pick).
    if (m_haptics) {
        m_haptics->confirm();
    }
    launch(item);
    emit actionChosen(item.id);
    emit dismissRequested();
}

bool RadialController::commitByIndex(int index)
{
    if (index < 0) {
        // -1 (or any negative) means the center hub action.
        commitItem(m_center);
        return true;
    }
    if (index >= m_items.size()) {
        qCWarning(lcRadial) << "commitByIndex out of range" << index
                            << "of" << m_items.size();
        return false;
    }
    commitItem(m_items.at(index));
    return true;
}

bool RadialController::commitById(const QString &actionId)
{
    if (actionId.isEmpty() || actionId == m_center.id
        || actionId == QLatin1String("center")) {
        commitItem(m_center);
        return true;
    }
    for (const MenuItem &item : m_items) {
        if (item.id == actionId) {
            commitItem(item);
            return true;
        }
    }
    qCWarning(lcRadial) << "commitById: no segment with id" << actionId;
    return false;
}

void RadialController::runMediaAction(const QString &verb)
{
    MenuItem item;
    item.id = verb;
    item.actionType = QStringLiteral("command");
    item.mediaVerb = verb;
    commitItem(item);
}

void RadialController::back()
{
    if (m_expandedIndex >= 0) {
        collapse(); // fold an open group first
        return;
    }
    if (m_menuStack.isEmpty()) {
        cancel();
    } else {
        goBack();
    }
}

void RadialController::cancel()
{
    if (m_haptics) {
        m_haptics->cancelBuzz();
    }
    qCDebug(lcRadial) << "cancelled";
    emit dismissRequested();
}

// -- flick (thumb-slide) steering ---------------------------------------
void RadialController::endFlick()
{
    if (m_flickMode) {
        m_flickMode = false;
        emit flickModeChanged();
    }
}

void RadialController::beginFlick()
{
    if (!m_flickMode) {
        m_flickMode = true;
        emit flickModeChanged();
    }
    // Engage the center as the "no direction yet" target until the first
    // vector lands; haptic ticks then fire as the highlight crosses segments.
    m_pointerEngaged = true;
    setHighlightedIndex(-1);
    emit highlightChanged();
    qCInfo(lcRadial) << "flick mode armed";
}

void RadialController::setFlickVector(int dx, int dy)
{
    if (!m_flickMode) {
        return; // no slide is steering the ring (or it already picked)
    }
    m_pointerEngaged = true;
    const int n = m_items.size();
    if (n == 0) {
        setHighlightedIndex(-1);
        emit highlightChanged();
        return;
    }
    // Too little net movement -> no direction yet (center stays the target).
    const qreal mag = std::hypot(static_cast<qreal>(dx), static_cast<qreal>(dy));
    if (mag < kFlickMinMag) {
        setHighlightedIndex(-1);
        emit highlightChanged();
        return;
    }
    // Same angle convention as the pointer path: degrees clockwise from 12
    // o'clock. Sensor +x is rightward and +y is "down" (matching screen Y), so
    // atan2(dx, -dy) lands an upward slide on the top segment.
    qreal deg = qRadiansToDegrees(std::atan2(static_cast<qreal>(dx),
                                             static_cast<qreal>(-dy)));
    qreal a = std::fmod(deg, 360.0);
    if (a < 0.0) {
        a += 360.0;
    }
    const qreal step = 360.0 / n;
    const int idx = static_cast<int>(std::lround(a / step)) % n;
    setHighlightedIndex(idx);
}

void RadialController::commitFlick()
{
    if (!m_flickMode) {
        return; // the ring was not being steered: nothing to pick
    }
    if (m_highlightedIndex >= 0 && m_highlightedIndex < m_items.size()) {
        qCInfo(lcRadial) << "flick commit -> segment" << m_highlightedIndex;
        commitItem(m_items.at(m_highlightedIndex));
    } else {
        // Released without a clear direction: dismiss without acting.
        qCInfo(lcRadial) << "flick released with no direction -> cancel";
        cancel();
    }
}

} // namespace mx4
