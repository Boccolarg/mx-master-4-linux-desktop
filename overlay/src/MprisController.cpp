#include "MprisController.h"

#include <QDBusArgument>
#include <QDBusConnection>
#include <QDBusConnectionInterface>
#include <QDBusMessage>
#include <QDBusMetaType>
#include <QDBusObjectPath>
#include <QDBusReply>
#include <QDBusVariant>
#include <QLoggingCategory>
#include <QTimer>

Q_LOGGING_CATEGORY(lcMpris, "mx4.mpris", QtInfoMsg)

namespace mx4 {

namespace {
constexpr auto kMprisPrefix = "org.mpris.MediaPlayer2.";
constexpr auto kMprisPath = "/org/mpris/MediaPlayer2";
constexpr auto kPlayerIface = "org.mpris.MediaPlayer2.Player";
constexpr auto kPropsIface = "org.freedesktop.DBus.Properties";

// Player.PlaybackStatus / metadata reads time out fast so a wedged player can
// never stall the overlay's UI thread.
constexpr int kCallTimeoutMs = 400;

// Thumb seek-scrub sensitivity: MPRIS microseconds of seek per raw sensor unit
// of net horizontal slide. ~25 ms/unit makes a comfortable slide cover a useful
// span (a few seconds to a couple of minutes) without being twitchy. Tunable.
constexpr qlonglong kScrubUsPerUnit = 25000;

// Every call goes through a plain QDBusMessage, never a QDBusInterface: the
// QDBusInterface constructor introspects the remote object SYNCHRONOUSLY with
// Qt's default 25 s timeout, so a wedged player could freeze the overlay's UI
// thread, and every property read cost an extra Introspect round trip.

// Properties.<method>(args) on the player, blocking for at most kCallTimeoutMs.
QDBusMessage propsCall(
    const QString &service, const QString &method, const QVariantList &args)
{
    QDBusMessage msg = QDBusMessage::createMethodCall(service,
        QString::fromLatin1(kMprisPath), QString::fromLatin1(kPropsIface),
        method);
    msg.setArguments(args);
    return QDBusConnection::sessionBus().call(
        msg, QDBus::Block, kCallTimeoutMs);
}

// One Player property, or an invalid QVariant on error/timeout.
QVariant getProp(const QString &service, const QString &name)
{
    const QDBusMessage reply = propsCall(service, QStringLiteral("Get"),
        {QString::fromLatin1(kPlayerIface), name});
    if (reply.type() != QDBusMessage::ReplyMessage
        || reply.arguments().isEmpty()) {
        return {};
    }
    return reply.arguments().constFirst().value<QDBusVariant>().variant();
}

// All Player properties in one round trip (empty on error/timeout).
QVariantMap getAllProps(const QString &service)
{
    const QDBusMessage reply = propsCall(
        service, QStringLiteral("GetAll"), {QString::fromLatin1(kPlayerIface)});
    if (reply.type() != QDBusMessage::ReplyMessage
        || reply.arguments().isEmpty()) {
        return {};
    }
    return qdbus_cast<QVariantMap>(reply.arguments().constFirst());
}

// Fire-and-forget Player.<method>(args): never blocks the UI thread.
void callPlayer(const QString &service, const QString &method,
    const QVariantList &args = {})
{
    QDBusMessage msg = QDBusMessage::createMethodCall(service,
        QString::fromLatin1(kMprisPath), QString::fromLatin1(kPlayerIface),
        method);
    msg.setArguments(args);
    QDBusConnection::sessionBus().asyncCall(msg);
}
} // namespace

MprisController::MprisController(QObject *parent)
    : QObject(parent)
    , m_pollTimer(new QTimer(this))
{
    // While playing, advance the position bar without waiting for a player to
    // emit anything (most don't emit Position changes).
    m_pollTimer->setInterval(500);
    connect(m_pollTimer, &QTimer::timeout, this, &MprisController::pollPosition);
}

void MprisController::pickPlayer()
{
    QDBusConnection bus = QDBusConnection::sessionBus();

    // Drop any prior PropertiesChanged subscription before re-choosing.
    if (!m_service.isEmpty()) {
        bus.disconnect(m_service, QString::fromLatin1(kMprisPath),
                       QString::fromLatin1(kPropsIface),
                       QStringLiteral("PropertiesChanged"), this,
                       SLOT(onPropertiesChanged(QString, QVariantMap, QStringList)));
        m_service.clear();
    }

    if (!bus.interface()) {
        return;
    }
    const QDBusReply<QStringList> names = bus.interface()->registeredServiceNames();
    if (!names.isValid()) {
        return;
    }

    QString firstMpris;
    QString playingMpris;
    for (const QString &name : names.value()) {
        if (!name.startsWith(QLatin1String(kMprisPrefix))) {
            continue;
        }
        if (firstMpris.isEmpty()) {
            firstMpris = name;
        }
        if (getProp(name, QStringLiteral("PlaybackStatus")).toString()
            == QLatin1String("Playing")) {
            playingMpris = name;
            break; // a playing player wins outright
        }
    }

    // Prefer the player that is actually playing; else the first one present.
    m_service = !playingMpris.isEmpty() ? playingMpris : firstMpris;
    if (m_service.isEmpty()) {
        m_playerName.clear();
        return;
    }
    // "org.mpris.MediaPlayer2.firefox.instance_1" -> "firefox".
    const int prefixLen = static_cast<int>(QString::fromLatin1(kMprisPrefix).length());
    m_playerName = m_service.mid(prefixLen).section(QLatin1Char('.'), 0, 0);
    bus.connect(m_service, QString::fromLatin1(kMprisPath),
                QString::fromLatin1(kPropsIface),
                QStringLiteral("PropertiesChanged"), this,
                SLOT(onPropertiesChanged(QString, QVariantMap, QStringList)));
    qCInfo(lcMpris) << "active player" << m_service;
}

QVariant MprisController::playerProp(const QString &name) const
{
    if (m_service.isEmpty()) {
        return {};
    }
    return getProp(m_service, name);
}

void MprisController::readAll()
{
    if (m_service.isEmpty()) {
        m_title.clear();
        m_artist.clear();
        m_artUrl.clear();
        m_trackId.clear();
        m_playing = false;
        m_canGoNext = m_canGoPrevious = m_canSeek = false;
        m_position = 0;
        m_length = 0;
        m_pollTimer->stop();
        emit changed();
        emit positionChanged();
        return;
    }

    // One GetAll instead of six separate Gets.
    const QVariantMap props = getAllProps(m_service);
    const QVariantMap meta
        = qdbus_cast<QVariantMap>(props.value(QStringLiteral("Metadata")));
    m_title = meta.value(QStringLiteral("xesam:title")).toString();
    m_artist = qdbus_cast<QStringList>(meta.value(QStringLiteral("xesam:artist")))
                   .join(QStringLiteral(", "));
    m_artUrl = meta.value(QStringLiteral("mpris:artUrl")).toString();
    m_length = meta.value(QStringLiteral("mpris:length")).toLongLong();
    m_trackId = meta.value(QStringLiteral("mpris:trackid"))
                    .value<QDBusObjectPath>()
                    .path();

    m_playing = props.value(QStringLiteral("PlaybackStatus")).toString()
        == QLatin1String("Playing");
    m_canGoNext = props.value(QStringLiteral("CanGoNext")).toBool();
    m_canGoPrevious = props.value(QStringLiteral("CanGoPrevious")).toBool();
    m_canSeek = props.value(QStringLiteral("CanSeek")).toBool();
    m_position = props.value(QStringLiteral("Position")).toLongLong();

    if (m_playing) {
        m_pollTimer->start();
    } else {
        m_pollTimer->stop();
    }
    emit changed();
    emit positionChanged();
}

void MprisController::refresh()
{
    // A fresh show starts un-scrubbed so a stale preview never lingers.
    m_scrubbing = false;
    pickPlayer();
    readAll();
}

void MprisController::suspend()
{
    m_scrubbing = false;
    m_pollTimer->stop();
}

void MprisController::pollPosition()
{
    if (m_service.isEmpty()) {
        m_pollTimer->stop();
        return;
    }
    // While scrubbing, the previewed position owns the bar — do not let the poll
    // yank it back to the live playback position under the user's thumb.
    if (m_scrubbing) {
        return;
    }
    m_position = playerProp(QStringLiteral("Position")).toLongLong();
    emit positionChanged();
}

void MprisController::onPropertiesChanged(const QString &iface,
                                          const QVariantMap &changed,
                                          const QStringList &invalidated)
{
    Q_UNUSED(iface);
    Q_UNUSED(changed);
    Q_UNUSED(invalidated);
    // Cheap + robust: re-read the whole player state rather than diffing the
    // a{sv}. Players emit this on track/state changes, which is exactly when we
    // want a full refresh.
    readAll();
}

void MprisController::playPause()
{
    if (m_service.isEmpty()) {
        return;
    }
    callPlayer(m_service, QStringLiteral("PlayPause"));
    // The PlaybackStatus updates after the call; re-read shortly to flip the
    // play/pause icon even for players that don't emit PropertiesChanged.
    QTimer::singleShot(150, this, &MprisController::readAll);
}

void MprisController::next()
{
    if (m_service.isEmpty()) {
        return;
    }
    callPlayer(m_service, QStringLiteral("Next"));
    QTimer::singleShot(200, this, &MprisController::readAll);
}

void MprisController::previous()
{
    if (m_service.isEmpty()) {
        return;
    }
    callPlayer(m_service, QStringLiteral("Previous"));
    QTimer::singleShot(200, this, &MprisController::readAll);
}

void MprisController::seekTo(qlonglong positionUs)
{
    if (m_service.isEmpty() || !m_canSeek || m_trackId.isEmpty()) {
        return;
    }
    // SetPosition(o TrackId, x Position) — absolute seek, ignored by the player
    // if TrackId no longer matches the current track (safe).
    callPlayer(m_service, QStringLiteral("SetPosition"),
        {QVariant::fromValue(QDBusObjectPath(m_trackId)),
            QVariant::fromValue<qlonglong>(positionUs)});
    m_position = positionUs; // optimistic; corrected by the next poll/refresh
    emit positionChanged();
}

void MprisController::scrubBy(int dx)
{
    if (m_service.isEmpty() || !m_canSeek || m_length <= 0) {
        return;
    }
    if (!m_scrubbing) {
        // First slide of this scrub: anchor at the current playback position.
        m_scrubbing = true;
        m_scrubStart = m_position;
    }
    qlonglong preview = m_scrubStart + static_cast<qlonglong>(dx) * kScrubUsPerUnit;
    if (preview < 0) {
        preview = 0;
    }
    if (preview > m_length) {
        preview = m_length;
    }
    m_scrubPosition = preview;
    emit positionChanged();
}

void MprisController::commitScrub()
{
    if (!m_scrubbing) {
        return;
    }
    m_scrubbing = false;
    seekTo(m_scrubPosition);
}

void MprisController::dismiss()
{
    emit dismissRequested();
}

} // namespace mx4
