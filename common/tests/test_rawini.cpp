// Unit test for common/RawIni.h. Every expected value below is what Python's
// configparser (interpolation=None, as the daemon uses) returns for the same
// text, so the overlay, the settings window and the daemon agree.
//
// Build and run (from the repository root):
//   g++ -std=c++17 -fPIC common/tests/test_rawini.cpp -I common
//       $(pkg-config --cflags --libs Qt6Core) -o /tmp/test_rawini
//   /tmp/test_rawini

#include "RawIni.h"

#include <QCoreApplication>
#include <QTemporaryDir>
#include <cstdio>

namespace {
int failures = 0;

void check(const QString &what, const QString &got, const QString &want)
{
    if (got != want) {
        std::fprintf(stderr, "FAIL %s\n  got:  [%s]\n  want: [%s]\n",
                     qPrintable(what), qPrintable(got), qPrintable(want));
        ++failures;
    }
}
} // namespace

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    using mx4::RawIni;

    const QString text = QStringLiteral(
        "; a comment\n"
        "[radial]\n"
        "1/command = notify-send \"Hello, world\"\n"
        "2/label = Files, Docs\n"
        "4/command = firefox https://example.com/?a=1;b=2\n"
        "5/command = echo a # b\n"
        "6/command = notify-send \"x\\ty\"\n"
        "Center/Command = gnome-system-monitor\n"
        "url: https://example.com/x\n"
        "multi = first\n"
        "  second\n"
        "# another comment\n"
        "[source:focus]\n"
        "enabled = false\n");
    const RawIni ini = RawIni::fromString(text);

    // Values are verbatim: quotes, commas, ';', '#' and backslashes survive.
    check("quoted comma", ini.value("radial/1/command").toString(),
          QStringLiteral("notify-send \"Hello, world\""));
    check("unquoted comma", ini.value("radial/2/label").toString(),
          QStringLiteral("Files, Docs"));
    check("semicolon", ini.value("radial/4/command").toString(),
          QStringLiteral("firefox https://example.com/?a=1;b=2"));
    check("hash", ini.value("radial/5/command").toString(),
          QStringLiteral("echo a # b"));
    check("backslash", ini.value("radial/6/command").toString(),
          QStringLiteral("notify-send \"x\\ty\""));
    // Keys are lower-cased, like configparser's optionxform.
    check("key case", ini.value("radial/center/command").toString(),
          QStringLiteral("gnome-system-monitor"));
    check("colon delimiter", ini.value("radial/url").toString(),
          QStringLiteral("https://example.com/x"));
    check("continuation", ini.value("radial/multi").toString(),
          QStringLiteral("first\nsecond"));
    check("literal section", ini.value("source:focus/enabled").toString(),
          QStringLiteral("false"));
    // Missing keys/sections give the fallback, or an invalid QVariant.
    check("fallback", ini.value("radial/missing", QStringLiteral("fb")).toString(),
          QStringLiteral("fb"));
    if (ini.value("nosection/key").isValid()) {
        std::fprintf(stderr, "FAIL missing key should be an invalid QVariant\n");
        ++failures;
    }
    if (!ini.contains("radial/url") || ini.contains("radial/missing")) {
        std::fprintf(stderr, "FAIL contains\n");
        ++failures;
    }
    if (!ini.hasKeys("radial") || ini.hasKeys("radial:apps")) {
        std::fprintf(stderr, "FAIL hasKeys\n");
        ++failures;
    }

    // Round trip through toString() keeps every value.
    const RawIni again = RawIni::fromString(ini.toString());
    for (const char *key : {"radial/1/command", "radial/2/label", "radial/4/command",
                            "radial/multi", "source:focus/enabled"}) {
        check(QStringLiteral("round trip %1").arg(key),
              again.value(QString::fromLatin1(key)).toString(),
              ini.value(QString::fromLatin1(key)).toString());
    }

    // removeSlotKeys drops count and "<n>/..." keys only.
    RawIni menu = RawIni::fromString(QStringLiteral(
        "[radial]\ncount = 2\n1/id = a\n2/id = b\ncenter/label = Files\n"
        "[radial:editor]\ncount = 1\n1/command = mx4-keys ctrl+shift+p\n"
        "[app_rings]\ncode = editor\n"));
    menu.removeSlotKeys(QStringLiteral("radial"));
    check("slot keys removed", menu.value("radial/1/id", QStringLiteral("-")).toString(),
          QStringLiteral("-"));
    check("center kept", menu.value("radial/center/label").toString(),
          QStringLiteral("Files"));
    // The settings window rewrites only [radial]; per-app rings survive a save.
    check("app ring slots kept",
          menu.value(QStringLiteral("radial:editor"), QStringLiteral("1/command"),
                     QString()).toString(),
          QStringLiteral("mx4-keys ctrl+shift+p"));
    check("app ring mapping kept",
          menu.value(QStringLiteral("app_rings"), QStringLiteral("code"), QString())
              .toString(),
          QStringLiteral("editor"));

    // write() + load() through a real file.
    QTemporaryDir dir;
    const QString path = dir.filePath(QStringLiteral("config.ini"));
    if (!ini.write(path)) {
        std::fprintf(stderr, "FAIL write\n");
        ++failures;
    }
    check("file round trip", RawIni::load(path).value("radial/1/command").toString(),
          QStringLiteral("notify-send \"Hello, world\""));

    if (failures == 0) {
        std::printf("test_rawini: all checks passed\n");
        return 0;
    }
    std::fprintf(stderr, "test_rawini: %d failure(s)\n", failures);
    return 1;
}
