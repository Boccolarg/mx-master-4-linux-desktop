// Unit test for common/RingSize.h: how big the ring is on each screen.
//
// Build and run (from the repository root):
//   g++ -std=c++17 -fPIC common/tests/test_ring_size.cpp -I common
//       $(pkg-config --cflags --libs Qt6Core) -o /tmp/test_ring_size
//   /tmp/test_ring_size

#include "RingSize.h"

#include <cmath>
#include <cstdio>

namespace {
int failures = 0;

void check(const char *what, double got, double want)
{
    if (std::fabs(got - want) > 0.005) {
        std::fprintf(
            stderr, "FAIL %s\n  got:  %.4f\n  want: %.4f\n", what, got, want);
        ++failures;
    }
}
} // namespace

int main()
{
    using namespace mx4::ringsize;

    check("medium", share(QStringLiteral("medium")), 0.30);
    check("default", share(QString()), 0.30);
    check("auto is medium", share(QStringLiteral("auto")), 0.30);
    check("small", share(QStringLiteral("small")), 0.24);
    check("large", share(QStringLiteral(" Large ")), 0.38);
    check("extra-large", share(QStringLiteral("extra-large")), 0.46);
    check("a percentage", share(QStringLiteral("28")), 0.28);
    check("with a sign", share(QStringLiteral("35%")), 0.35);
    check("too small", share(QStringLiteral("3")), 0.15);
    check("too big", share(QStringLiteral("90")), 0.70);
    check("nonsense", share(QStringLiteral("huge")), 0.30);

    // The user's screens, as Qt sees them at a 1.396 desktop scale: a 4K
    // monitor (2160 / 1.396 = 1547), a 1440p one (1032) and a laptop (917).
    check("4K medium is the original size", scale(0.30, 1547), 1.009);
    check("1440p medium", scale(0.30, 1032), 0.673);
    check("laptop medium", scale(0.30, 917), 0.598);
    check("never too small", scale(0.15, 600), 0.4);
    check("never too big", scale(0.70, 4320), 2.0);
    check("no screen", scale(0.30, 0), 1.0);

    if (failures == 0) {
        std::printf("test_ring_size: all checks passed\n");
        return 0;
    }
    std::fprintf(stderr, "test_ring_size: %d failure(s)\n", failures);
    return 1;
}
