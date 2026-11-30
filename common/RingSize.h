#ifndef MX4_RINGSIZE_H
#define MX4_RINGSIZE_H

// How big the ring is drawn, from [radial] size in config.ini. The ring takes
// a share of the height of the screen it opens on, so it looks the same on a
// 4K monitor, a 1440p one and a laptop panel, whatever their scaling:
//
//   size = small | medium | large | extra-large   (24 / 30 / 38 / 46 %)
//   size = 28                                      (28 % of the height)
//
// medium is the default: 30 % is how the ring looked on the 4K monitor it was
// first drawn for. Header-only; shared by the overlay and its unit test.

#include <QString>
#include <QtGlobal>

namespace mx4::ringsize {

// The ring's design size: 460 px across at a scale of 1.0.
inline constexpr double kDesignDiameter = 460.0;
// The window around it at a scale of 1.0 (room for a group's fan, which
// reaches about 390 px from the centre in a media ring).
inline constexpr double kDesignWindow = 800.0;

inline constexpr double kDefaultShare = 0.30;

// The share of the screen's height a [radial] size value asks for.
inline double share(const QString &value)
{
    const QString v = value.trimmed().toLower();
    if (v == QLatin1String("small")) {
        return 0.24;
    }
    if (v.isEmpty() || v == QLatin1String("medium")
        || v == QLatin1String("auto")) {
        return kDefaultShare;
    }
    if (v == QLatin1String("large")) {
        return 0.38;
    }
    if (v == QLatin1String("extra-large") || v == QLatin1String("xlarge")
        || v == QLatin1String("extra large")) {
        return 0.46;
    }
    QString number = v;
    if (number.endsWith(QLatin1Char('%'))) {
        number.chop(1);
    }
    bool ok = false;
    const double percent = number.trimmed().toDouble(&ok);
    if (!ok || percent <= 0) {
        return kDefaultShare;
    }
    return qBound(0.15, percent / 100.0, 0.70);
}

// The drawing scale for a screen whose height is screenHeight logical pixels
// (as Qt sees it, after any desktop scaling). Bounded so the text stays
// readable and the window fits.
inline double scale(double share, int screenHeight)
{
    if (screenHeight <= 0) {
        return 1.0;
    }
    return qBound(0.4, share * screenHeight / kDesignDiameter, 2.0);
}

} // namespace mx4::ringsize

#endif // MX4_RINGSIZE_H
