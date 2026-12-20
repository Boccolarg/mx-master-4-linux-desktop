#ifndef MX4_WINDOWLIST_H
#define MX4_WINDOWLIST_H

#include <QImage>
#include <QString>
#include <QVector>

namespace mx4::windowlist {

/**
 * The open windows, for the Window switcher ring (common/OpenWindows.h has the
 * rules). X11 only, through Qt's own xcb connection: elsewhere (a native
 * Wayland overlay, or a build without xcb) the list is always empty.
 */
struct OpenWindow
{
    quint32 id = 0;
    QString label; // the app's name, or the title when it has several here
    QString icon;  // a theme icon, an absolute path, or iconId(id)
    bool current = false; // the window the ring was opened over
    bool minimized = false;
};

// Remember the focused window before the ring takes the focus, so the list
// can mark it. Call before each show.
void noteActiveWindow();

// The windows on the current workspace and on the pointer's monitor, in the
// taskbar's order.
QVector<OpenWindow> windowsHere();

// Ask the window manager to bring this window forward (unminimized, focused).
bool activate(quint32 id);

// Ask the window manager to close this window, as its close button would (the
// app may still ask about unsaved work).
bool close(quint32 id);

// "x11-window:<id>": the icon name of a window's own icon (_NET_WM_ICON),
// served by the overlay's icon provider through windowIcon().
QString iconId(quint32 id);
bool parseIconId(const QString &name, quint32 *id);
QImage windowIcon(quint32 id, int size);

// Read the installed applications now (they are otherwise read at the first
// Window switcher ring), so that ring opens without the wait.
void warmUp();

} // namespace mx4::windowlist

#endif // MX4_WINDOWLIST_H
