// Unit test for common/IconTint.h: flat icons are recoloured, colourful ones
// kept.
//
// Build and run (from the repository root):
//   g++ -std=c++17 -fPIC common/tests/test_icon_tint.cpp -I common
//       $(pkg-config --cflags --libs Qt6Gui) -o /tmp/test_icon_tint
//   /tmp/test_icon_tint

#include "IconTint.h"

#include <cstdio>

namespace {
int failures = 0;

void check(const char *what, bool ok)
{
    if (!ok) {
        std::fprintf(stderr, "FAIL %s\n", what);
        ++failures;
    }
}

// A 16x16 icon: a light grey square with an anti-aliased (half alpha) rim.
QImage flatIcon()
{
    QImage image(16, 16, QImage::Format_ARGB32);
    image.fill(Qt::transparent);
    for (int y = 3; y < 13; ++y) {
        for (int x = 3; x < 13; ++x) {
            const bool rim = x == 3 || y == 3 || x == 12 || y == 12;
            image.setPixel(x, y, qRgba(0xdf, 0xdf, 0xdf, rim ? 120 : 255));
        }
    }
    return image;
}
} // namespace

int main()
{
    const QColor blue(QStringLiteral("#89b4fa"));
    const QImage flat = flatIcon();
    check("light grey icon is flat", mx4::isFlatIcon(flat));
    const QImage tinted = mx4::tintFlatIcon(flat, blue);
    check("body takes the tint",
        tinted.pixel(8, 8) == qRgba(0x89, 0xb4, 0xfa, 255));
    check("rim keeps its alpha",
        qAlpha(tinted.pixel(3, 8)) == 120 && qBlue(tinted.pixel(3, 8)) == 0xfa);
    check("transparent stays transparent", qAlpha(tinted.pixel(0, 0)) == 0);

    // Small shading differences still count as one colour.
    QImage shaded = flat;
    shaded.setPixel(8, 8, qRgba(0xd0, 0xd0, 0xd0, 255));
    check("slight shading is still flat", mx4::isFlatIcon(shaded));

    // An app logo: two clearly different colours.
    QImage logo = flat;
    for (int x = 3; x < 13; ++x) {
        logo.setPixel(x, 8, qRgba(0xf3, 0x8b, 0xa8, 255));
    }
    check("two colours are not flat", !mx4::isFlatIcon(logo));
    check("colourful icon is unchanged", mx4::tintFlatIcon(logo, blue) == logo);

    QImage empty(16, 16, QImage::Format_ARGB32);
    empty.fill(Qt::transparent);
    check("an empty icon is not flat", !mx4::isFlatIcon(empty));
    check("no tint leaves it alone", mx4::tintFlatIcon(flat, QColor()) == flat);

    check("parses #rrggbb",
        mx4::iconColorFrom(QStringLiteral(" #89b4fa ")) == blue);
    check("empty means none", !mx4::iconColorFrom(QString()).isValid());
    check("junk means none",
        !mx4::iconColorFrom(QStringLiteral("not a colour")).isValid());

    if (failures == 0) {
        std::printf("test_icon_tint: all checks passed\n");
        return 0;
    }
    std::fprintf(stderr, "test_icon_tint: %d failure(s)\n", failures);
    return 1;
}
