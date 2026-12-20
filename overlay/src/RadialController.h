#ifndef MX4_RADIALCONTROLLER_H
#define MX4_RADIALCONTROLLER_H

#include <QObject>
#include <QString>
#include <QVariantList>

#include "MenuConfig.h"

namespace mx4 {

class DaemonHaptics;

/**
 * The QML-facing brain of the radial menu. Exposes the menu model, the
 * highlighted index (driven by pointer angle and/or keyboard), and the
 * verbs the QML drives: highlightFromAngle(), commit(), cancel().
 *
 * Ownership: parented into the QObject tree; the DaemonHaptics it uses is
 * injected and owned by the caller (not deleted here).
 */
class RadialController : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QVariantList segments READ segments NOTIFY menuChanged)
    Q_PROPERTY(QString centerLabel READ centerLabel NOTIFY menuChanged)
    Q_PROPERTY(QString centerIcon READ centerIcon NOTIFY menuChanged)
    Q_PROPERTY(int highlightedIndex READ highlightedIndex NOTIFY highlightChanged)
    Q_PROPERTY(bool centerHighlighted READ centerHighlighted NOTIFY highlightChanged)
    // True while the ring is being steered by a thumb-slide (flick) rather than
    // the mouse pointer; QML uses it to show a "slide to pick" affordance.
    Q_PROPERTY(bool flickMode READ flickMode NOTIFY flickModeChanged)
    // True while a media ring ("style = media") is shown: QML then draws the
    // playing track and the volume gauge, and media actions keep it open.
    Q_PROPERTY(bool mediaMode READ mediaMode NOTIFY menuChanged)
    // The center's media action ("play-pause", ...), or "" when it has none.
    Q_PROPERTY(QString centerVerb READ centerVerb NOTIFY menuChanged)
    // True while a Window switcher ring ("style = windows") is shown: its
    // slots are the open windows (QML says so when there are none).
    Q_PROPERTY(bool windowsMode READ windowsMode NOTIFY menuChanged)
    // An open group: the index of its slot (-1 = none), and its ring's slots,
    // fanned out around the ring beside it. childHighlightedIndex is the
    // highlighted one of those (-1 = none).
    Q_PROPERTY(int expandedIndex READ expandedIndex NOTIFY expansionChanged)
    Q_PROPERTY(
        QVariantList childSegments READ childSegments NOTIFY expansionChanged)
    Q_PROPERTY(int childHighlightedIndex READ childHighlightedIndex NOTIFY
            highlightChanged)

public:
    explicit RadialController(DaemonHaptics *haptics, QObject *parent = nullptr);

    // Replace the active menu (e.g. on Show(menuId)).
    void setMenu(const MenuConfig &config);

    QVariantList segments() const { return m_segments; }
    QString centerLabel() const { return m_center.label; }
    QString centerIcon() const { return m_center.iconName; }
    int highlightedIndex() const { return m_highlightedIndex; }
    bool centerHighlighted() const
    {
        return m_highlightedIndex < 0 && m_childHighlighted < 0
            && m_pointerEngaged;
    }
    bool flickMode() const { return m_flickMode; }
    bool mediaMode() const { return m_mediaMode; }
    QString centerVerb() const { return m_center.mediaVerb; }
    bool windowsMode() const { return m_windowsMode; }
    int expandedIndex() const { return m_expandedIndex; }
    QVariantList childSegments() const { return m_childSegments; }
    int childHighlightedIndex() const { return m_childHighlighted; }

    // Start a program detached, in its own systemd scope when the overlay runs
    // as a service (so it outlives an overlay restart). argv[0] is the program.
    static bool startProgram(const QStringList &argv);

public slots:
    // deg measured clockwise from 12 o'clock (0..360). Inside the dead-zone
    // radius the QML passes a negative radius to keep the center hub active.
    void highlightFromAngle(qreal deg, qreal radius, qreal deadZone);

    // Highlight nothing, not even the hub (the pointer is on the volume gauge).
    void clearHighlight();

    // Highlight a slot of the open group's fan (index into childSegments).
    void highlightChild(int index);

    // Fold an open group's fan away (a click outside it, right-click).
    void collapse();

    // Middle-click: close the highlighted window of a Window switcher (in the
    // ring or in an open fan). Its slot goes at once and the ring stays open,
    // so several can be closed in a row. Anything else: nothing.
    void closeHighlighted();

    // Keyboard navigation (arrow keys / tab).
    void highlightNext();
    void highlightPrev();

    // Commit the current highlight (release / Enter). If nothing is
    // highlighted (a press-release with no movement) the CENTER action runs.
    void commit();

    // Programmatic commit (D-Bus Overlay.Commit / .Activate). Drives the SAME
    // commit()/launch path as a user release, so the full show->commit->launch
    // chain is automatable on Wayland without a physical tap.
    //   commitByIndex(-1)         -> the center action
    //   commitByIndex(0..n-1)     -> that segment
    //   commitById("<id>")        -> the segment (or center) with that id
    // Returns whether a matching item was found and committed.
    bool commitByIndex(int index);
    bool commitById(const QString &actionId);

    // Dismiss without acting (Escape / outside click).
    void cancel();

    // Right-click / Backspace: back to the parent ring, or close at the root.
    void back();

    // Run a media action as if a slot with it was picked (the media ring's
    // track line shows the player, its level pill mutes).
    void runMediaAction(const QString &verb);

    // Flick (thumb-slide) steering, driven by the daemon over D-Bus:
    //   beginFlick()            enter flick mode (no mouse pick; highlight by dir)
    //   setFlickVector(dx, dy)  highlight the segment at that slide direction
    //   commitFlick()           activate the highlighted segment, else cancel
    void beginFlick();
    void setFlickVector(int dx, int dy);
    void commitFlick();

signals:
    void menuChanged();
    void highlightChanged();
    void flickModeChanged();
    void expansionChanged();
    // Emitted on commit with the chosen item id; main wires this to the D-Bus
    // Overlay.ActionChosen signal and to window dismissal.
    void actionChosen(const QString &actionId);
    // Asks the window/app to hide & quit-or-idle.
    void dismissRequested();
    // A media action picked in a media ring, run inside the overlay (main
    // wires it to the MPRIS and volume controllers).
    void mediaActionRequested(const QString &verb);
    // A window picked in a Window switcher ring; main brings it forward once
    // the ring has closed.
    void windowActivationRequested(uint windowId);
    // A window middle-clicked in a Window switcher: main asks it to close.
    void windowCloseRequested(uint windowId);

private:
    void setHighlightedIndex(int idx);
    void launch(const MenuItem &item);
    // Shared commit tail: launch/navigate per item.actionType. command/noop
    // launch + dismiss; "submenu" drills in; "back" returns to the parent.
    void commitItem(const MenuItem &item);
    // Swap the live menu to `config`. asSubmenu replaces the center hub with a
    // "Back" item so any sub-ring can return to its parent.
    void applyMenu(const MenuConfig &config, bool asSubmenu);
    // Drill into / return from a nested menu (no dismiss).
    void enterSubmenu(const QString &submenuId);
    void goBack();
    // Leave flick mode: the thumb was released, so the pointer drives again.
    void endFlick();
    // Open the group at main-ring index (or fold it if it is the open one).
    void toggleExpansion(int index);
    // Forget the open group without signalling (a new ring replaces it).
    void clearExpansion();

    DaemonHaptics *m_haptics; // not owned
    MenuItem m_center;
    QVector<MenuItem> m_items;
    QVariantList m_segments;   // QML-friendly mirror of m_items
    int m_highlightedIndex = -1;
    bool m_pointerEngaged = false;
    bool m_flickMode = false;       // steered by thumb-slide, not the pointer
    bool m_mediaMode = false;       // the shown ring is a media ring
    bool m_windowsMode = false;     // the shown ring is a Window switcher
    int m_expandedIndex = -1;       // the open group's slot (-1 = none)
    QVector<MenuItem> m_children;   // its ring's slots, fanned out
    QVariantList m_childSegments;   // QML mirror of m_children
    int m_childHighlighted = -1;    // highlighted slot of the fan
    QString m_currentMenuId;        // id of the menu currently shown
    QStringList m_menuStack;        // ancestor menu ids (empty at the root)
};

} // namespace mx4

#endif // MX4_RADIALCONTROLLER_H
