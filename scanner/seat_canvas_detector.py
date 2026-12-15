"""
PVR CLASSIC canvas pixel reader.

The region is provisional. Do not enable SOLD_OUT classification
until the CLASSIC two-row coordinates are visually confirmed.
"""

CANVAS_WIDTH = 1769
CANVAS_HEIGHT = 920

CLASSIC_REGION = {
    "x": 100,
    "y": 675,
    "width": 800,
    "height": 100,
}

MIN_OPAQUE_PIXELS = 1000


def classify_pixel_counts(green, opaque, total, region_confirmed=False):
    values = (green, opaque, total)

    if any(type(v) is not int or v < 0 for v in values):
        return "UNKNOWN"

    if total <= 0 or green > opaque or opaque > total:
        return "UNKNOWN"

    if opaque < MIN_OPAQUE_PIXELS:
        return "UNKNOWN"

    if not region_confirmed:
        return "UNKNOWN"

    return "AVAILABLE" if green > 0 else "SOLD_OUT"


async def read_classic_region(page):
    """Read pixels from the first BookMyShow canvas without a screenshot."""
    try:
        result = await page.evaluate("""() => {
            const canvases = Array.from(document.querySelectorAll('canvas'));
            if (!canvases.length) {
                return { error: 'NO_CANVAS' };
            }

            const canvas = canvases[0];
            const x = 100, y = 675, width = 800, height = 100;

            if (canvas.width !== 1769 || canvas.height !== 920) {
                return {
                    error: 'UNEXPECTED_CANVAS_DIMENSIONS',
                    width: canvas.width,
                    height: canvas.height
                };
            }

            if (x < 0 || y < 0 ||
                x + width > canvas.width ||
                y + height > canvas.height) {
                return { error: 'REGION_OUT_OF_BOUNDS' };
            }

            try {
                const ctx = canvas.getContext('2d', { willReadFrequently: true });
                if (!ctx) return { error: 'NO_2D_CONTEXT' };

                const data = ctx.getImageData(x, y, width, height).data;
                let green = 0;
                let opaque = 0;

                for (let i = 0; i < data.length; i += 4) {
                    const r = data[i];
                    const g = data[i + 1];
                    const b = data[i + 2];
                    const a = data[i + 3];

                    if (a > 0) opaque++;

                    // Green-dominant seat pixels; threshold can be calibrated.
                    if (
                        a > 0 &&
                        g >= 80 &&
                        g > r * 1.25 &&
                        g > b * 1.15
                    ) {
                        green++;
                    }
                }

                return {
                    canvas_index: 0,
                    width: canvas.width,
                    height: canvas.height,
                    region: { x, y, width, height },
                    green_pixels: green,
                    opaque_pixels: opaque,
                    total_pixels: width * height
                };
            } catch (error) {
                return { error: 'CANVAS_READ_FAILED', message: String(error) };
            }
        }""")

        if result.get("error"):
            return {"status": "UNKNOWN", **result}

        result["status"] = classify_pixel_counts(
            green=result["green_pixels"],
            opaque=result["opaque_pixels"],
            total=result["total_pixels"],
            region_confirmed=False,
        )
        return result

    except Exception as exc:
        return {
            "status": "UNKNOWN",
            "error": "PLAYWRIGHT_READ_FAILED",
            "message": str(exc),
        }
