#ifndef MX4_VOLUMECONTROLLER_H
#define MX4_VOLUMECONTROLLER_H

#include <QObject>
#include <QString>
#include <QStringList>

#include <functional>

class QTimer;

namespace mx4 {

/**
 * The default output's volume for the media ring's gauge, read and set with
 * the sound server's own command-line tool: wpctl (PipeWire / WirePlumber)
 * when installed, otherwise pactl (PulseAudio, or PipeWire's pulse layer).
 *
 * Every call runs asynchronously, so the overlay never waits on the sound
 * server. Changes made while one is still being applied are merged into the
 * next, so a fast wheel spin or a drag along the gauge stays smooth. While the
 * ring is up the level is re-read every 1.5 s to follow changes made
 * elsewhere (the panel applet, media keys).
 */
class VolumeController : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool available READ available NOTIFY changed)
    Q_PROPERTY(int percent READ percent NOTIFY changed)
    Q_PROPERTY(bool muted READ muted NOTIFY changed)

public:
    explicit VolumeController(QObject *parent = nullptr);

    bool available() const { return m_available; }
    int percent() const { return m_percent; }
    bool muted() const { return m_muted; }

    // Output parsers, public for the unit test.
    //   wpctl get-volume:      "Volume: 0.45" or "Volume: 0.45 [MUTED]"
    //   pactl get-sink-volume: "Volume: front-left: 29491 /  45% / ..."
    //   pactl get-sink-mute:   "Mute: yes" / "Mute: no"
    static bool parseWpctl(const QString &out, int *percent, bool *muted);
    static bool parsePactlVolume(const QString &out, int *percent);
    static bool parsePactlMute(const QString &out, bool *muted);

public slots:
    // Read the level now and keep following it (call when a media ring shows).
    void refresh();
    // Stop following it (call when the ring hides).
    void suspend();
    // Set the level (0..100; above 100 only if it already was). Unmutes.
    void setPercent(int percent);
    // Step the level by delta percent. Unmutes.
    void stepBy(int delta);
    void toggleMute();

signals:
    void changed();

private:
    enum class Tool { None, Wpctl, Pactl };

    // Run the tool with args; done gets its stdout ("" on failure).
    void run(const QStringList &args,
        const std::function<void(const QString &)> &done = {});
    void read();
    void applyPending();

    Tool m_tool = Tool::None;
    QString m_program;
    bool m_available = false;
    int m_percent = 0;
    bool m_muted = false;
    int m_pendingPercent = -1; // a level waiting to be applied
    bool m_pendingUnmute = false;
    bool m_writing = false; // a set is running
    bool m_reading = false; // a read is running
    QTimer *m_poll;
};

} // namespace mx4

#endif // MX4_VOLUMECONTROLLER_H
