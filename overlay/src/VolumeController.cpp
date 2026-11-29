#include "VolumeController.h"

#include <QLoggingCategory>
#include <QProcess>
#include <QProcessEnvironment>
#include <QRegularExpression>
#include <QStandardPaths>
#include <QtGlobal>
#include <QTimer>

#include <cmath>

Q_LOGGING_CATEGORY(lcVolume, "mx4.volume", QtInfoMsg)

namespace mx4 {

namespace {
constexpr int kPollMs = 1500;
// A wedged sound server must not leave a process behind forever.
constexpr int kProcessTimeoutMs = 3000;

const QString kWpctlSink = QStringLiteral("@DEFAULT_AUDIO_SINK@");
const QString kPactlSink = QStringLiteral("@DEFAULT_SINK@");
} // namespace

VolumeController::VolumeController(QObject *parent)
    : QObject(parent)
    , m_poll(new QTimer(this))
{
    m_program = QStandardPaths::findExecutable(QStringLiteral("wpctl"));
    if (!m_program.isEmpty()) {
        m_tool = Tool::Wpctl;
    } else {
        m_program = QStandardPaths::findExecutable(QStringLiteral("pactl"));
        if (!m_program.isEmpty()) {
            m_tool = Tool::Pactl;
        }
    }
    if (m_tool == Tool::None) {
        qCInfo(lcVolume) << "neither wpctl nor pactl found; no volume gauge";
    }
    m_poll->setInterval(kPollMs);
    connect(m_poll, &QTimer::timeout, this, &VolumeController::read);
}

bool VolumeController::parseWpctl(const QString &out, int *percent, bool *muted)
{
    static const QRegularExpression re(
        QStringLiteral("Volume:\\s*([0-9]+(?:\\.[0-9]+)?)"));
    const QRegularExpressionMatch m = re.match(out);
    if (!m.hasMatch()) {
        return false;
    }
    *percent = static_cast<int>(std::lround(m.captured(1).toDouble() * 100.0));
    *muted = out.contains(QLatin1String("[MUTED]"));
    return true;
}

bool VolumeController::parsePactlVolume(const QString &out, int *percent)
{
    static const QRegularExpression re(QStringLiteral("([0-9]+)%"));
    const QRegularExpressionMatch m = re.match(out);
    if (!m.hasMatch()) {
        return false;
    }
    *percent = m.captured(1).toInt();
    return true;
}

bool VolumeController::parsePactlMute(const QString &out, bool *muted)
{
    static const QRegularExpression re(QStringLiteral("Mute:\\s*(\\S+)"));
    const QRegularExpressionMatch m = re.match(out);
    if (!m.hasMatch()) {
        return false;
    }
    *muted = m.captured(1).toLower() == QLatin1String("yes");
    return true;
}

void VolumeController::run(
    const QStringList &args, const std::function<void(const QString &)> &done)
{
    auto *proc = new QProcess(this);
    // Untranslated output ("Mute: yes", a dot as the decimal separator).
    QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
    env.insert(QStringLiteral("LC_ALL"), QStringLiteral("C"));
    proc->setProcessEnvironment(env);
    proc->setProgram(m_program);
    proc->setArguments(args);
    auto *timeout = new QTimer(proc);
    timeout->setSingleShot(true);
    connect(timeout, &QTimer::timeout, proc, &QProcess::kill);
    connect(proc, &QProcess::finished, this,
        [proc, done](int code, QProcess::ExitStatus status) {
            const QString out = (status == QProcess::NormalExit && code == 0)
                ? QString::fromUtf8(proc->readAllStandardOutput())
                : QString();
            proc->deleteLater();
            if (done) {
                done(out);
            }
        });
    connect(proc, &QProcess::errorOccurred, this,
        [proc, done](QProcess::ProcessError error) {
            if (error != QProcess::FailedToStart) {
                return; // finished() follows and reports it
            }
            proc->deleteLater();
            if (done) {
                done(QString());
            }
        });
    timeout->start(kProcessTimeoutMs);
    proc->start();
}

void VolumeController::refresh()
{
    if (m_tool == Tool::None) {
        return;
    }
    read();
    m_poll->start();
}

void VolumeController::suspend()
{
    m_poll->stop();
}

void VolumeController::read()
{
    if (m_tool == Tool::None || m_reading || m_writing) {
        return;
    }
    m_reading = true;
    // A read that lands after a newer change would undo it on screen.
    const auto apply = [this](bool ok, int percent, bool muted) {
        m_reading = false;
        if (m_writing || m_pendingPercent >= 0) {
            return;
        }
        if (ok != m_available
            || (ok && (percent != m_percent || muted != m_muted))) {
            m_available = ok;
            if (ok) {
                m_percent = percent;
                m_muted = muted;
            }
            emit changed();
        }
    };
    if (m_tool == Tool::Wpctl) {
        run({QStringLiteral("get-volume"), kWpctlSink},
            [apply](const QString &out) {
                int percent = 0;
                bool muted = false;
                const bool ok = parseWpctl(out, &percent, &muted);
                apply(ok, percent, muted);
            });
        return;
    }
    run({QStringLiteral("get-sink-volume"), kPactlSink},
        [this, apply](const QString &volumeOut) {
            int percent = 0;
            if (!parsePactlVolume(volumeOut, &percent)) {
                apply(false, 0, false);
                return;
            }
            run({QStringLiteral("get-sink-mute"), kPactlSink},
                [apply, percent](const QString &muteOut) {
                    bool muted = false;
                    parsePactlMute(muteOut, &muted);
                    apply(true, percent, muted);
                });
        });
}

void VolumeController::setPercent(int percent)
{
    if (m_tool == Tool::None) {
        return;
    }
    // Never push the level past 100 %; a level already above it (raised in
    // the sound settings) may only come down.
    percent = qBound(0, percent, qMax(100, m_percent));
    const bool unmute = m_muted;
    if (percent == m_percent && !unmute) {
        return;
    }
    m_percent = percent; // shown at once; the tool catches up
    m_muted = false;
    m_pendingPercent = percent;
    m_pendingUnmute = m_pendingUnmute || unmute;
    emit changed();
    if (!m_writing) {
        applyPending();
    }
}

void VolumeController::stepBy(int delta)
{
    if (delta > 0 && m_percent >= 100) {
        // Already at (or above) the top: only unmute.
        setPercent(m_percent);
        return;
    }
    setPercent(m_percent + delta);
}

void VolumeController::applyPending()
{
    if (m_pendingPercent < 0) {
        return;
    }
    const int percent = m_pendingPercent;
    const bool unmute = m_pendingUnmute;
    m_pendingPercent = -1;
    m_pendingUnmute = false;
    m_writing = true;

    const auto finish = [this](const QString &) {
        m_writing = false;
        if (m_pendingPercent >= 0) {
            applyPending();
        } else {
            read();
        }
    };
    const auto setLevel = [this, percent, finish]() {
        if (m_tool == Tool::Wpctl) {
            run({QStringLiteral("set-volume"), kWpctlSink,
                    QString::number(percent / 100.0, 'f', 2)},
                finish);
        } else {
            run({QStringLiteral("set-sink-volume"), kPactlSink,
                    QString::number(percent) + QLatin1Char('%')},
                finish);
        }
    };
    if (!unmute) {
        setLevel();
        return;
    }
    const QStringList unmuteArgs = m_tool == Tool::Wpctl
        ? QStringList {QStringLiteral("set-mute"), kWpctlSink,
              QStringLiteral("0")}
        : QStringList {
              QStringLiteral("set-sink-mute"), kPactlSink, QStringLiteral("0")};
    run(unmuteArgs, [setLevel](const QString &) { setLevel(); });
}

void VolumeController::toggleMute()
{
    if (m_tool == Tool::None) {
        return;
    }
    m_muted = !m_muted; // shown at once
    emit changed();
    m_writing = true;
    const QStringList args = m_tool == Tool::Wpctl
        ? QStringList {QStringLiteral("set-mute"), kWpctlSink,
              QStringLiteral("toggle")}
        : QStringList {QStringLiteral("set-sink-mute"), kPactlSink,
              QStringLiteral("toggle")};
    run(args, [this](const QString &) {
        m_writing = false;
        if (m_pendingPercent >= 0) {
            applyPending();
        } else {
            read();
        }
    });
}

} // namespace mx4
