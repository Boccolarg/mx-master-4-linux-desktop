#include "WindowList.h"

#include "OpenWindows.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QElapsedTimer>
#include <QFileInfo>
#include <QGuiApplication>
#include <QIcon>
#include <QLocale>
#include <QLoggingCategory>
#include <QStandardPaths>

#if defined(MX4_HAVE_XCB)
#include <QtGui/qguiapplication_platform.h>
#include <xcb/xcb.h>

#include <cstdlib>
#include <cstring>
#include <memory>
#endif

Q_LOGGING_CATEGORY(lcWindows, "mx4.windows", QtInfoMsg)

namespace mx4::windowlist {

namespace {

const QString kIconPrefix = QStringLiteral("x11-window:");

#if defined(MX4_HAVE_XCB)

// The installed applications, read once, and again when an unknown window
// shows up a minute later (an app installed meanwhile).
struct AppCache
{
    openwindows::AppIndex index;
    qint64 readAt = 0;
    bool read = false;
};

AppCache &appCache()
{
    static AppCache cache;
    return cache;
}

void readApps()
{
    QElapsedTimer timer;
    timer.start();
    AppCache &cache = appCache();
    cache.index = openwindows::scanApplications(
        QStandardPaths::standardLocations(QStandardPaths::ApplicationsLocation),
        QLocale::system().name());
    cache.readAt = QDateTime::currentMSecsSinceEpoch();
    cache.read = true;
    qCInfo(lcWindows) << "read the installed apps in" << timer.elapsed()
                      << "ms";
}

// The app's name and icon for a window ("" when unknown). Copied out: a new
// read replaces the entries.
QPair<QString, QString> appFor(const QString &instance, const QString &wmClass)
{
    AppCache &cache = appCache();
    if (!cache.read) {
        readApps();
    }
    const openwindows::AppEntry *app = cache.index.find(instance, wmClass);
    if (!app
        && QDateTime::currentMSecsSinceEpoch() - cache.readAt > 60 * 1000) {
        readApps();
        app = cache.index.find(instance, wmClass);
    }
    return app ? qMakePair(app->name, app->icon) : QPair<QString, QString>();
}

// The icon a slot shows: the app's (from the theme, or its file), else the
// window's own, else one the theme has for the window's class.
QString iconFor(const QString &appIcon, quint32 id, bool hasOwnIcon,
    const QString &instance, const QString &wmClass)
{
    if (!appIcon.isEmpty()) {
        if (QFileInfo(appIcon).isAbsolute()) {
            if (QFileInfo::exists(appIcon)) {
                return appIcon;
            }
        } else if (QIcon::hasThemeIcon(appIcon)) {
            return appIcon;
        }
    }
    if (hasOwnIcon) {
        return iconId(id);
    }
    for (const QString &name : {instance.toLower(), wmClass.toLower()}) {
        if (!name.isEmpty() && QIcon::hasThemeIcon(name)) {
            return name;
        }
    }
    return QStringLiteral("application-x-executable");
}

xcb_connection_t *connection()
{
    if (!qGuiApp) {
        return nullptr;
    }
    auto *x11 = qGuiApp->nativeInterface<QNativeInterface::QX11Application>();
    return x11 ? x11->connection() : nullptr;
}

xcb_window_t rootWindow(xcb_connection_t *c)
{
    return xcb_setup_roots_iterator(xcb_get_setup(c)).data->root;
}

template <typename T> std::unique_ptr<T, decltype(&std::free)> owned(T *reply)
{
    return std::unique_ptr<T, decltype(&std::free)>(reply, &std::free);
}

struct Atoms
{
    xcb_atom_t clientList = XCB_ATOM_NONE;
    xcb_atom_t stacking = XCB_ATOM_NONE;
    xcb_atom_t currentDesktop = XCB_ATOM_NONE;
    xcb_atom_t activeWindow = XCB_ATOM_NONE;
    xcb_atom_t wmDesktop = XCB_ATOM_NONE;
    xcb_atom_t windowType = XCB_ATOM_NONE;
    xcb_atom_t typeNormal = XCB_ATOM_NONE;
    xcb_atom_t typeDialog = XCB_ATOM_NONE;
    xcb_atom_t state = XCB_ATOM_NONE;
    xcb_atom_t skipTaskbar = XCB_ATOM_NONE;
    xcb_atom_t hidden = XCB_ATOM_NONE;
    xcb_atom_t netWmName = XCB_ATOM_NONE;
    xcb_atom_t pid = XCB_ATOM_NONE;
    xcb_atom_t icon = XCB_ATOM_NONE;
};

xcb_atom_t intern(xcb_connection_t *c, const QByteArray &name)
{
    auto reply = owned(xcb_intern_atom_reply(
        c, xcb_intern_atom(c, 0, name.size(), name.constData()), nullptr));
    return reply ? reply->atom : XCB_ATOM_NONE;
}

const Atoms &atoms(xcb_connection_t *c)
{
    static Atoms a;
    static xcb_connection_t *internedFor = nullptr;
    if (internedFor == c) {
        return a;
    }
    struct Want
    {
        const char *name;
        xcb_atom_t *atom;
    };
    const Want wants[] = {{"_NET_CLIENT_LIST", &a.clientList},
        {"_NET_CLIENT_LIST_STACKING", &a.stacking},
        {"_NET_CURRENT_DESKTOP", &a.currentDesktop},
        {"_NET_ACTIVE_WINDOW", &a.activeWindow},
        {"_NET_WM_DESKTOP", &a.wmDesktop},
        {"_NET_WM_WINDOW_TYPE", &a.windowType},
        {"_NET_WM_WINDOW_TYPE_NORMAL", &a.typeNormal},
        {"_NET_WM_WINDOW_TYPE_DIALOG", &a.typeDialog},
        {"_NET_WM_STATE", &a.state},
        {"_NET_WM_STATE_SKIP_TASKBAR", &a.skipTaskbar},
        {"_NET_WM_STATE_HIDDEN", &a.hidden}, {"_NET_WM_NAME", &a.netWmName},
        {"_NET_WM_PID", &a.pid}, {"_NET_WM_ICON", &a.icon}};
    QVector<xcb_intern_atom_cookie_t> cookies;
    for (const Want &want : wants) {
        cookies << xcb_intern_atom(
            c, 0, uint16_t(std::strlen(want.name)), want.name);
    }
    for (int i = 0; i < cookies.size(); ++i) {
        auto reply = owned(xcb_intern_atom_reply(c, cookies.at(i), nullptr));
        *wants[i].atom = reply ? reply->atom : XCB_ATOM_NONE;
    }
    internedFor = c;
    return a;
}

xcb_get_property_cookie_t ask(
    xcb_connection_t *c, xcb_window_t window, xcb_atom_t atom, uint32_t words)
{
    return xcb_get_property(
        c, 0, window, atom, XCB_GET_PROPERTY_TYPE_ANY, 0, words);
}

struct Property
{
    QByteArray bytes;
    int format = 0;
};

Property take(xcb_connection_t *c, xcb_get_property_cookie_t cookie)
{
    Property p;
    auto reply = owned(xcb_get_property_reply(c, cookie, nullptr));
    if (reply && reply->type != XCB_ATOM_NONE) {
        p.format = reply->format;
        p.bytes = QByteArray(
            static_cast<const char *>(xcb_get_property_value(reply.get())),
            xcb_get_property_value_length(reply.get()));
    }
    return p;
}

QVector<quint32> words(const Property &p)
{
    if (p.format != 32) {
        return {};
    }
    QVector<quint32> out(p.bytes.size() / 4);
    std::memcpy(out.data(), p.bytes.constData(), size_t(out.size()) * 4);
    return out;
}

// WM_CLASS: "instance\0class\0".
QPair<QString, QString> wmClassOf(const Property &p)
{
    const QList<QByteArray> parts = p.bytes.split('\0');
    return {QString::fromLocal8Bit(parts.value(0)),
        QString::fromLocal8Bit(parts.value(1))};
}

bool isOurs(const QString &instance, const QVector<quint32> &pid)
{
    return instance == QLatin1String("mx4-radial")
        || (!pid.isEmpty()
            && pid.first() == quint32(QCoreApplication::applicationPid()));
}

quint32 s_lastActive = 0;

#endif // MX4_HAVE_XCB

} // namespace

QString iconId(quint32 id)
{
    return kIconPrefix + QString::number(id);
}

bool parseIconId(const QString &name, quint32 *id)
{
    if (!name.startsWith(kIconPrefix)) {
        return false;
    }
    bool ok = false;
    *id = name.mid(kIconPrefix.size()).toUInt(&ok);
    return ok;
}

#if defined(MX4_HAVE_XCB)

void noteActiveWindow()
{
    xcb_connection_t *c = connection();
    if (!c) {
        return;
    }
    const Atoms &a = atoms(c);
    const QVector<quint32> active
        = words(take(c, ask(c, rootWindow(c), a.activeWindow, 1)));
    if (active.isEmpty() || active.first() == 0) {
        return;
    }
    const xcb_window_t window = active.first();
    const auto cls = ask(c, window, XCB_ATOM_WM_CLASS, 256);
    const auto pid = ask(c, window, a.pid, 1);
    const QString instance = wmClassOf(take(c, cls)).first;
    if (!isOurs(instance, words(take(c, pid)))) {
        s_lastActive = window;
    }
}

QVector<OpenWindow> windowsHere()
{
    QVector<OpenWindow> out;
    xcb_connection_t *c = connection();
    if (!c) {
        return out;
    }
    QElapsedTimer timer;
    timer.start();
    noteActiveWindow();
    const Atoms &a = atoms(c);
    const xcb_window_t root = rootWindow(c);

    const auto clientsCookie = ask(c, root, a.clientList, 4096);
    const auto stackingCookie = ask(c, root, a.stacking, 4096);
    const auto desktopCookie = ask(c, root, a.currentDesktop, 1);
    const auto pointerCookie = xcb_query_pointer(c, root);
    const QVector<quint32> clients = words(take(c, clientsCookie));
    const QVector<quint32> stacking = words(take(c, stackingCookie));
    const quint32 desktop = words(take(c, desktopCookie)).value(0, 0);
    QPoint pointer;
    if (auto p = owned(xcb_query_pointer_reply(c, pointerCookie, nullptr))) {
        pointer = QPoint(p->root_x, p->root_y);
    }
    // Each monitor's work area, from Muffin/Mutter (_GTK_WORKAREAS_D<n>);
    // without them every monitor counts as one.
    QVector<QRect> areas;
    const xcb_atom_t areasAtom = intern(
        c, QByteArrayLiteral("_GTK_WORKAREAS_D") + QByteArray::number(desktop));
    if (areasAtom != XCB_ATOM_NONE) {
        const QVector<quint32> v = words(take(c, ask(c, root, areasAtom, 256)));
        for (int i = 0; i + 3 < v.size(); i += 4) {
            areas << QRect(
                int(v[i]), int(v[i + 1]), int(v[i + 2]), int(v[i + 3]));
        }
    }

    // Ask about every window at once, then read the answers.
    struct Asked
    {
        xcb_get_property_cookie_t cls, desk, type, state, transient, name,
            legacyName, pid, icon;
        xcb_get_geometry_cookie_t geometry;
        xcb_translate_coordinates_cookie_t position;
    };
    QVector<Asked> asked;
    asked.reserve(clients.size());
    for (const quint32 w : clients) {
        asked << Asked {ask(c, w, XCB_ATOM_WM_CLASS, 256),
            ask(c, w, a.wmDesktop, 1), ask(c, w, a.windowType, 32),
            ask(c, w, a.state, 64), ask(c, w, XCB_ATOM_WM_TRANSIENT_FOR, 1),
            ask(c, w, a.netWmName, 512), ask(c, w, XCB_ATOM_WM_NAME, 512),
            ask(c, w, a.pid, 1), ask(c, w, a.icon, 2), xcb_get_geometry(c, w),
            xcb_translate_coordinates(c, w, root, 0, 0)};
    }
    QVector<openwindows::Candidate> candidates;
    QStringList titles;
    QVector<bool> minimized;
    QVector<bool> ownIcon;
    for (int i = 0; i < clients.size(); ++i) {
        const Asked &k = asked.at(i);
        const auto cls = wmClassOf(take(c, k.cls));
        const QVector<quint32> desk = words(take(c, k.desk));
        const QVector<quint32> types = words(take(c, k.type));
        const QVector<quint32> states = words(take(c, k.state));
        const QVector<quint32> transient = words(take(c, k.transient));
        const Property name = take(c, k.name);
        const Property legacyName = take(c, k.legacyName);
        const QVector<quint32> pid = words(take(c, k.pid));
        const Property icon = take(c, k.icon);
        auto geometry = owned(xcb_get_geometry_reply(c, k.geometry, nullptr));
        auto position
            = owned(xcb_translate_coordinates_reply(c, k.position, nullptr));

        openwindows::Candidate w;
        w.instance = cls.first;
        w.wmClass = cls.second;
        w.desktop = desk.value(0, desktop);
        if (geometry && position) {
            w.center = QPoint(position->dst_x + geometry->width / 2,
                position->dst_y + geometry->height / 2);
        }
        const bool taskbarType = types.isEmpty()
            || types.first() == a.typeNormal || types.first() == a.typeDialog;
        const bool isTransient = !transient.isEmpty() && transient.first() != 0
            && transient.first() != root;
        w.taskbar = taskbarType && !isTransient
            && !states.contains(a.skipTaskbar) && !isOurs(w.instance, pid);
        w.stackRank = stacking.indexOf(clients.at(i));
        candidates << w;
        titles << (!name.bytes.isEmpty()
                ? QString::fromUtf8(name.bytes)
                : QString::fromLatin1(legacyName.bytes));
        minimized << states.contains(a.hidden);
        ownIcon << !icon.bytes.isEmpty();
    }

    const QVector<int> kept
        = openwindows::pick(candidates, desktop, areas, pointer);
    QStringList appNames;
    QStringList appIcons;
    QVector<QStringList> names;
    QStringList keptTitles;
    for (const int i : kept) {
        const openwindows::Candidate &w = candidates.at(i);
        const auto app = appFor(w.instance, w.wmClass);
        appNames << (!app.first.isEmpty() ? app.first
                : !w.wmClass.isEmpty()    ? w.wmClass
                                          : w.instance);
        appIcons << app.second;
        names << QStringList {app.first, w.wmClass, w.instance};
        keptTitles << titles.at(i);
    }
    const QStringList labels = openwindows::labels(appNames, keptTitles, names);
    for (int n = 0; n < kept.size(); ++n) {
        const int i = kept.at(n);
        const openwindows::Candidate &w = candidates.at(i);
        const quint32 id = clients.at(i);
        out << OpenWindow {id, labels.at(n),
            iconFor(appIcons.at(n), id, ownIcon.at(i), w.instance, w.wmClass),
            id == s_lastActive, minimized.at(i)};
    }
    qCInfo(lcWindows) << out.size() << "of" << clients.size()
                      << "windows on workspace" << desktop
                      << "and this monitor, in" << timer.elapsed() << "ms";
    return out;
}

bool activate(quint32 id)
{
    xcb_connection_t *c = connection();
    if (!c || id == 0) {
        return false;
    }
    // EWMH: source 2 (a pager or taskbar), which window managers honour
    // without focus-stealing checks. It also unminimizes the window.
    xcb_client_message_event_t event;
    std::memset(&event, 0, sizeof(event));
    event.response_type = XCB_CLIENT_MESSAGE;
    event.format = 32;
    event.window = id;
    event.type = atoms(c).activeWindow;
    event.data.data32[0] = 2;
    event.data.data32[1] = XCB_CURRENT_TIME;
    event.data.data32[2] = 0;
    xcb_send_event(c, 0, rootWindow(c),
        XCB_EVENT_MASK_SUBSTRUCTURE_REDIRECT
            | XCB_EVENT_MASK_SUBSTRUCTURE_NOTIFY,
        reinterpret_cast<const char *>(&event));
    xcb_flush(c);
    qCInfo(lcWindows) << "activate window" << Qt::hex << Qt::showbase << id;
    return true;
}

bool close(quint32 id)
{
    xcb_connection_t *c = connection();
    if (!c || id == 0) {
        return false;
    }
    // EWMH _NET_CLOSE_WINDOW: the timestamp, then source 2 (a pager).
    xcb_client_message_event_t event;
    std::memset(&event, 0, sizeof(event));
    event.response_type = XCB_CLIENT_MESSAGE;
    event.format = 32;
    event.window = id;
    event.type = intern(c, QByteArrayLiteral("_NET_CLOSE_WINDOW"));
    event.data.data32[0] = XCB_CURRENT_TIME;
    event.data.data32[1] = 2;
    xcb_send_event(c, 0, rootWindow(c),
        XCB_EVENT_MASK_SUBSTRUCTURE_REDIRECT
            | XCB_EVENT_MASK_SUBSTRUCTURE_NOTIFY,
        reinterpret_cast<const char *>(&event));
    xcb_flush(c);
    qCInfo(lcWindows) << "close window" << Qt::hex << Qt::showbase << id;
    return true;
}

QImage windowIcon(quint32 id, int size)
{
    xcb_connection_t *c = connection();
    if (!c || id == 0) {
        return {};
    }
    // _NET_WM_ICON: width, height, then width*height ARGB pixels, for each
    // size the window offers. Take the smallest at least as big as asked,
    // else the biggest.
    const QVector<quint32> v
        = words(take(c, ask(c, id, atoms(c).icon, 1u << 22)));
    int best = -1;
    int bestW = 0;
    int bestH = 0;
    for (int i = 0; i + 2 <= v.size();) {
        const qint64 w = v.at(i);
        const qint64 h = v.at(i + 1);
        if (w <= 0 || h <= 0 || w > 4096 || h > 4096
            || i + 2 + w * h > v.size()) {
            break;
        }
        const bool bigEnough = qMax(w, h) >= size;
        const bool bestBigEnough = qMax(bestW, bestH) >= size;
        if (best < 0
            || (bigEnough && (!bestBigEnough || w * h < qint64(bestW) * bestH))
            || (!bigEnough && !bestBigEnough
                && w * h > qint64(bestW) * bestH)) {
            best = i;
            bestW = int(w);
            bestH = int(h);
        }
        i += int(2 + w * h);
    }
    if (best < 0) {
        return {};
    }
    // Format_ARGB32 keeps each pixel as 0xAARRGGBB, as _NET_WM_ICON does.
    QImage image(bestW, bestH, QImage::Format_ARGB32);
    for (int y = 0; y < bestH; ++y) {
        std::memcpy(image.scanLine(y), v.constData() + best + 2 + y * bestW,
            size_t(bestW) * 4);
    }
    return image;
}

void warmUp()
{
    if (connection() && !appCache().read) {
        readApps();
    }
}

#else // no xcb: the Window switcher ring stays empty

void noteActiveWindow() { }

QVector<OpenWindow> windowsHere()
{
    return {};
}

bool activate(quint32)
{
    return false;
}

bool close(quint32)
{
    return false;
}

QImage windowIcon(quint32, int)
{
    return {};
}

void warmUp() { }

#endif // MX4_HAVE_XCB

} // namespace mx4::windowlist
