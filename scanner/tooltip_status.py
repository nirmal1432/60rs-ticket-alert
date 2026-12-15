from datetime import datetime, time


TIER_BY_THEATRE = {
    "PVR Grand Mall Velachery": "CLASSIC",
    "Cinepolis BSR Mall OMR Thoraipakkam": "NORMAL",
}


def format_bms_time(value):
    if isinstance(value, time):
        return value.strftime("%I:%M %p")

    raw = str(value).strip().upper()

    for fmt in ("%H:%M:%S", "%H:%M", "%I:%M %p", "%I:%M%p"):
        try:
            return datetime.strptime(raw, fmt).strftime("%I:%M %p")
        except ValueError:
            continue

    return raw


def classify_status(text):
    value = (text or "").strip().upper()

    if "SOLD OUT" in value:
        return "SOLD_OUT"

    if value in {
        "AVAILABLE",
        "FAST FILLING",
        "FILLING FAST",
        "ALMOST FULL",
    }:
        return "AVAILABLE"

    return "UNKNOWN"


async def read_tooltip_status(
    page,
    theatre_name,
    show_time,
    button_locator=None,
    row_identity=None
):
    target_tier = TIER_BY_THEATRE.get(theatre_name)

    if not target_tier:
        return "UNKNOWN"

    time_text = format_bms_time(show_time)
    stage = "START"

    if button_locator is None:
        button_locator = page.locator(
            f'div[role="button"][aria-label="Book {time_text}"]'
        ).first

    tooltip = page.locator(
        "div.sc-1skzbbo-1:has(.sc-1skzbbo-3)"
    ).last

    try:
        stage = "CHECK_BUTTON"

        button_count = await button_locator.count()

        if button_count == 0:
            print(f"❌ BUTTON NOT FOUND | {time_text}")
            return "UNKNOWN"

        await button_locator.wait_for(
            state="visible",
            timeout=10000
        )

        # BMS grey disabled button means all ticket tiers are sold out.
        stage = "CHECK_DISABLED_STATUS"

        button_state = await button_locator.evaluate("""el => ({
            ariaDisabled: el.getAttribute("aria-disabled"),
            color: (el.getAttribute("color") || "").toUpperCase()
        })""")

        if (
            button_state["ariaDisabled"] == "true"
            and button_state["color"] == "#999999"
        ):
            print(
                f"🚫 GREY DISABLED SHOWTIME = SOLD_OUT | "
                f"{theatre_name} | {time_text}"
            )
            return "SOLD_OUT"

        stage = "SLOW_SCROLL"

        scroll_result = await button_locator.evaluate("""async el => {
            let scroller = el.parentElement;

            while (scroller && scroller !== document.body) {
                const style = getComputedStyle(scroller);
                const canScroll =
                    scroller.scrollHeight > scroller.clientHeight + 5 &&
                    /auto|scroll/.test(style.overflowY);

                if (canScroll) break;
                scroller = scroller.parentElement;
            }

            const useWindow = !scroller || scroller === document.body;
            let steps = 0;

            while (steps < 50) {
                const rect = el.getBoundingClientRect();

                const viewTop = useWindow ? 0 : scroller.getBoundingClientRect().top;
                const viewBottom = useWindow
                    ? window.innerHeight
                    : scroller.getBoundingClientRect().bottom;

                if (rect.top >= viewTop + 20 &&
                    rect.bottom <= viewBottom - 20) {
                    break;
                }

                const direction = rect.bottom > viewBottom - 20 ? 1 : -1;
                const amount = direction * 100;

                if (useWindow) {
                    window.scrollBy(0, amount);
                } else {
                    scroller.scrollTop += amount;
                }

                steps++;
                await new Promise(resolve => setTimeout(resolve, 150));
            }

            return {
                steps,
                finalTop: el.getBoundingClientRect().top,
                finalBottom: el.getBoundingClientRect().bottom,
                scrollContainer: useWindow ? "window" : scroller.className
            };
        }""")

        print(f"🐢 SLOW SCROLL | {time_text} | {scroll_result}")

        await page.wait_for_timeout(500)

        stage = "MOVE_MOUSE_AWAY"
        await page.mouse.move(0, 0)

        try:
            await tooltip.wait_for(
                state="hidden",
                timeout=1500
            )
        except Exception:
            pass

        stage = "RELOCATE_BUTTON"

        if row_identity is not None:
            inner = page.locator(
                ".ReactVirtualized__Grid"
            ).first.locator(
                ".ReactVirtualized__Grid__innerScrollContainer"
            )

            rows = inner.locator(":scope > div")
            row_count = await rows.count()
            matches = []

            for index in range(row_count):
                candidate = rows.nth(index)

                identity = await candidate.evaluate("""row => {
                    const title = row.querySelector("a[href*='/movies/']");
                    const language = row.querySelector("a[href*='languages=']");
                    const format = title
                        ? title.parentElement.querySelector("span")
                        : null;

                    return {
                        title: title?.innerText.trim() || "",
                        language: language?.innerText.trim() || "",
                        format: format?.innerText.trim() || ""
                    };
                }""")

                actual_format = (
                    identity["format"].strip().lstrip(",").strip()
                )
                expected_format = (
                    row_identity["format"].strip().lstrip(",").strip()
                )

                if (
                    identity["title"] == row_identity["title"]
                    and identity["language"] == row_identity["language"]
                    and actual_format == expected_format
                ):
                    matches.append(candidate)

            if len(matches) != 1:
                raise RuntimeError(
                    "Could not uniquely relocate movie row after scroll: "
                    f"{row_identity['title']} | "
                    f"Matches: {len(matches)}"
                )

            button_locator = matches[0].locator(
                f'div[role="button"][aria-label="Book {time_text}"]'
            )

            if await button_locator.count() != 1:
                raise RuntimeError(
                    f"Could not uniquely relocate showtime button: {time_text}"
                )

            await button_locator.wait_for(
                state="visible",
                timeout=5000
            )

            # Re-check disabled state using the relocated button.
            relocated_state = await button_locator.evaluate("""el => ({
                ariaDisabled: el.getAttribute("aria-disabled"),
                color: (el.getAttribute("color") || "").toUpperCase()
            })""")

            if (
                relocated_state["ariaDisabled"] == "true"
                and relocated_state["color"] == "#999999"
            ):
                print(
                    f"🚫 GREY DISABLED SHOWTIME = SOLD_OUT | "
                    f"{theatre_name} | {time_text}"
                )
                return "SOLD_OUT"

        stage = "HOVER_ACTION"

        await button_locator.hover(timeout=10000)

        print(f"🖱️ HOVER ACTION OK | {time_text}")

        stage = "WAIT_TOOLTIP"

        await tooltip.wait_for(
            state="visible",
            timeout=5000
        )

        print(f"✅ TOOLTIP VISIBLE | {time_text}")

        stage = "READ_TIER"

        rows = tooltip.locator(".sc-1skzbbo-3")
        row_count = await rows.count()

        print(
            f"📋 TOOLTIP ROWS: {row_count} | "
            f"Target: {target_tier} | {time_text}"
        )

        for index in range(row_count):
            row = rows.nth(index)

            tier = (
                await row.locator(".sc-1skzbbo-5").inner_text()
            ).strip().upper()

            status_text = await row.locator(
                ".sc-1skzbbo-6"
            ).inner_text()

            print(
                f"   TIER: {tier} | STATUS: {status_text.strip()}"
            )

            if tier == target_tier:
                return classify_status(status_text)

        print(f"⚠️ TARGET TIER NOT FOUND | {target_tier}")
        return "UNKNOWN"

    except Exception as exc:
        print(
            f"⚠️ TOOLTIP UNKNOWN | {theatre_name} | "
            f"{time_text} | Stage: {stage} | "
            f"Error: {type(exc).__name__}: {exc}"
        )

        if stage == "WAIT_TOOLTIP":
            try:
                button_info = await button_locator.evaluate("""el => {
                    const r = el.getBoundingClientRect();
                    return {
                        html: el.outerHTML.slice(0, 1500),
                        rect: {
                            x: r.x, y: r.y,
                            width: r.width, height: r.height
                        },
                        visible: !!(r.width && r.height)
                    };
                }""")

                print("🔬 BUTTON DEBUG:", button_info)

                tooltip_info = await page.locator(
                    "div.sc-1skzbbo-1"
                ).evaluate_all("""els => els.map(el => ({
                    text: (el.innerText || '').slice(0, 500),
                    visible: !!(el.offsetWidth || el.offsetHeight),
                    html: el.outerHTML.slice(0, 1000)
                }))""")

                print("🔬 TOOLTIP DEBUG:", tooltip_info)

                mouse_info = await page.evaluate("""() => ({
                    hoveredElement: document.elementFromPoint(
                        window.__lastMouseX || 0,
                        window.__lastMouseY || 0
                    )?.outerHTML?.slice(0, 500) || null
                })""")

                print("🔬 PAGE DEBUG:", mouse_info)

            except Exception as debug_exc:
                print("Debug collection failed:", debug_exc)

        return "UNKNOWN"
