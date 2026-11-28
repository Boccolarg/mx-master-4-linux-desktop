#pragma once

// RawIni — read and write ~/.config/mx4desktop/config.ini exactly the way the
// daemon's Python configparser does, shared by the overlay and the settings
// window.
//
// Why not QSettings: its INI format is not configparser's. It turns an unquoted
// comma into a list (which reads back as an EMPTY string), strips double quotes
// before a command is split into argv, treats ';' as the start of a comment and
// expands '\t'-style escapes. Values like `notify-send "Hello, world"` or a URL
// with ';' were silently broken, and the settings window wrote the broken value
// back on save.
//
// Semantics (configparser defaults):
//   * "[section]" headers; section names are case-sensitive and literal
//     ("[source:focus]", "[radial:apps]").
//   * "key = value" or "key: value", split at the first '=' or ':'. Keys are
//     lower-cased (configparser's optionxform) and may contain '/'
//     ("center/command", "3/id"). Values are kept verbatim after trimming.
//   * Only whole-line comments ('#' or ';' first). No inline comments, no
//     escapes, no quote processing.
//   * An indented line continues the previous value (joined with '\n').
//
// Order of sections and keys is preserved, so unknown content survives a save.

#include <QFile>
#include <QList>
#include <QPair>
#include <QSaveFile>
#include <QString>
#include <QTextStream>
#include <QVariant>

namespace mx4 {

class RawIni
{
public:
    // Parse `path`. A missing or unreadable file gives an empty model.
    static RawIni load(const QString &path)
    {
        RawIni ini;
        QFile f(path);
        if (!f.open(QIODevice::ReadOnly | QIODevice::Text)) {
            return ini;
        }
        QTextStream in(&f);
        ini.parse(in);
        return ini;
    }

    // Parse INI text (used by load(), and by tests).
    static RawIni fromString(const QString &text)
    {
        RawIni ini;
        QString copy = text;
        QTextStream in(&copy, QIODevice::ReadOnly);
        ini.parse(in);
        return ini;
    }

    // QSettings-style lookup: "section/key", split at the FIRST '/', so
    // "radial/center/command" is key "center/command" in [radial]. Returns an
    // invalid QVariant (or `fallback`) when absent, else the verbatim string.
    QVariant value(const QString &path, const QVariant &fallback = QVariant()) const
    {
        const int slash = path.indexOf(QLatin1Char('/'));
        if (slash <= 0) {
            return fallback;
        }
        return value(path.left(slash), path.mid(slash + 1), fallback);
    }

    QVariant value(const QString &section, const QString &key,
                   const QVariant &fallback) const
    {
        const int s = indexOf(section);
        if (s < 0) {
            return fallback;
        }
        const QString k = key.toLower();
        for (const auto &kv : m_sections.at(s).entries) {
            if (kv.first == k) {
                return QVariant(kv.second);
            }
        }
        return fallback;
    }

    // QSettings-style "section/key" presence check.
    bool contains(const QString &path) const { return value(path).isValid(); }

    // True if [section] exists and holds at least one key.
    bool hasKeys(const QString &section) const
    {
        const int s = indexOf(section);
        return s >= 0 && !m_sections.at(s).entries.isEmpty();
    }

    // Set (or insert) key=value under section, preserving order.
    void set(const QString &section, const QString &key, const QString &value)
    {
        Section &sec = sectionRef(section);
        const QString k = key.toLower();
        for (auto &kv : sec.entries) {
            if (kv.first == k) {
                kv.second = value;
                return;
            }
        }
        sec.entries.append({k, value});
    }

    // Drop "count" and every "<number>/..." key from [section], so a shrunken
    // segment list leaves no stale higher-index slots behind.
    void removeSlotKeys(const QString &section)
    {
        const int s = indexOf(section);
        if (s < 0) {
            return;
        }
        QList<QPair<QString, QString>> kept;
        for (const auto &kv : m_sections.at(s).entries) {
            const QString &k = kv.first;
            if (k == QLatin1String("count")) {
                continue;
            }
            const int slash = k.indexOf(QLatin1Char('/'));
            bool numericSlot = false;
            if (slash > 0) {
                k.left(slash).toInt(&numericSlot);
            }
            if (!numericSlot) {
                kept.append(kv);
            }
        }
        m_sections[s].entries = kept;
    }

    // Write in configparser's layout ("[section]\nkey = value\n\n"), atomically.
    bool write(const QString &path) const
    {
        QSaveFile f(path);
        if (!f.open(QIODevice::WriteOnly | QIODevice::Text)) {
            return false;
        }
        QTextStream out(&f);
        out << toString();
        out.flush();
        return f.commit();
    }

    QString toString() const
    {
        QString text;
        for (const Section &sec : m_sections) {
            text += QLatin1Char('[') + sec.name + QStringLiteral("]\n");
            for (const auto &kv : sec.entries) {
                // configparser writes continuation lines indented by a tab.
                QString v = kv.second;
                v.replace(QLatin1Char('\n'), QStringLiteral("\n\t"));
                text += kv.first + QStringLiteral(" = ") + v + QLatin1Char('\n');
            }
            text += QLatin1Char('\n');
        }
        return text;
    }

private:
    struct Section
    {
        QString name;
        QList<QPair<QString, QString>> entries;
    };

    void parse(QTextStream &in)
    {
        int current = -1;
        QString lastKey;
        while (!in.atEnd()) {
            const QString line = in.readLine();
            const QString trimmed = line.trimmed();
            if (trimmed.isEmpty() || trimmed.startsWith(QLatin1Char('#'))
                || trimmed.startsWith(QLatin1Char(';'))) {
                continue;
            }
            // Indented line after a key: continuation of that key's value.
            const bool indented =
                line.startsWith(QLatin1Char(' ')) || line.startsWith(QLatin1Char('\t'));
            if (indented && current >= 0 && !lastKey.isEmpty()) {
                for (auto &kv : m_sections[current].entries) {
                    if (kv.first == lastKey) {
                        kv.second += QLatin1Char('\n') + trimmed;
                    }
                }
                continue;
            }
            if (trimmed.startsWith(QLatin1Char('[')) && trimmed.endsWith(QLatin1Char(']'))) {
                const QString name = trimmed.mid(1, trimmed.size() - 2);
                sectionRef(name);
                current = indexOf(name);
                lastKey.clear();
                continue;
            }
            if (current < 0) {
                continue; // key before any section: configparser rejects it
            }
            const int eq = trimmed.indexOf(QLatin1Char('='));
            const int colon = trimmed.indexOf(QLatin1Char(':'));
            int split = eq;
            if (split < 0 || (colon >= 0 && colon < split)) {
                split = colon;
            }
            if (split <= 0) {
                continue;
            }
            const QString key = trimmed.left(split).trimmed().toLower();
            const QString val = trimmed.mid(split + 1).trimmed();
            set(m_sections.at(current).name, key, val);
            lastKey = key;
        }
    }

    int indexOf(const QString &name) const
    {
        for (int i = 0; i < m_sections.size(); ++i) {
            if (m_sections.at(i).name == name) {
                return i;
            }
        }
        return -1;
    }

    Section &sectionRef(const QString &name)
    {
        const int i = indexOf(name);
        if (i >= 0) {
            return m_sections[i];
        }
        m_sections.append(Section{name, {}});
        return m_sections.last();
    }

    QList<Section> m_sections;
};

} // namespace mx4
