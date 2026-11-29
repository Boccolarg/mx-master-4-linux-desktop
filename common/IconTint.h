#ifndef MX4_ICONTINT_H
#define MX4_ICONTINT_H

// Recolour flat icons, for [radial] icon_color.
//
// Icon themes mix flat, single-colour icons (Papirus' action icons are one
// light grey) with colourful ones (app logos, Papirus' category icons). With
// icon_color set, the ring paints every flat icon in that colour, so a ring of
// shortcut icons can match the desktop's palette; colourful icons are left as
// they are. The settings window's preview does the same
// (mx4d/settings/icontint.py).

#include <QColor>
#include <QImage>

namespace mx4 {

// Pixels at least this opaque decide whether an icon is flat; fainter ones
// (anti-aliased edges, half-transparent parts) only keep their alpha.
constexpr int kFlatIconAlpha = 200;
// How far (per channel, 0..255) a visible pixel may drift and still count as
// the same colour.
constexpr int kFlatIconTolerance = 40;

// True when every clearly visible pixel has (about) the same colour.
inline bool isFlatIcon(const QImage &icon)
{
    const QImage image = icon.convertToFormat(QImage::Format_ARGB32);
    bool haveRef = false;
    QRgb ref = 0;
    int seen = 0;
    for (int y = 0; y < image.height(); ++y) {
        const auto *line
            = reinterpret_cast<const QRgb *>(image.constScanLine(y));
        for (int x = 0; x < image.width(); ++x) {
            const QRgb px = line[x];
            if (qAlpha(px) < kFlatIconAlpha) {
                continue;
            }
            if (!haveRef) {
                ref = px;
                haveRef = true;
            } else if (qAbs(qRed(px) - qRed(ref)) > kFlatIconTolerance
                || qAbs(qGreen(px) - qGreen(ref)) > kFlatIconTolerance
                || qAbs(qBlue(px) - qBlue(ref)) > kFlatIconTolerance) {
                return false;
            }
            ++seen;
        }
    }
    return seen >= 8;
}

// The icon in ``tint`` (alpha kept) if it is flat; otherwise unchanged.
inline QImage tintFlatIcon(const QImage &icon, const QColor &tint)
{
    if (!tint.isValid() || icon.isNull() || !isFlatIcon(icon)) {
        return icon;
    }
    QImage image = icon.convertToFormat(QImage::Format_ARGB32);
    for (int y = 0; y < image.height(); ++y) {
        auto *line = reinterpret_cast<QRgb *>(image.scanLine(y));
        for (int x = 0; x < image.width(); ++x) {
            line[x]
                = qRgba(tint.red(), tint.green(), tint.blue(), qAlpha(line[x]));
        }
    }
    return image;
}

// [radial] icon_color: "#rrggbb" (or any colour name Qt knows); empty or
// unparsable means "leave icons as the theme draws them".
inline QColor iconColorFrom(const QString &value)
{
    const QString s = value.trimmed();
    if (s.isEmpty()) {
        return {};
    }
    QColor color(s);
    return color.isValid() ? color : QColor();
}

} // namespace mx4

#endif // MX4_ICONTINT_H
