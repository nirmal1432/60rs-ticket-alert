import os
import csv
import time
import argparse
import asyncio
from datetime import datetime
from playwright.async_api import async_playwright
from scanner.show_discovery import sync_discovered_shows
from scanner.tooltip_status import read_tooltip_status
from scanner.status_manager import update_show_status
from backend.app.database import get_connection


# CSV Audit Log Files
ALL_LOGS_CSV = "60rs_tickets.csv"

# Safe file writing lock across concurrent async tasks
FILE_LOCK = asyncio.Lock()

# Target Cinema URLs
URLS = {
    "PVR Grand Mall Velachery": "https://in.bookmyshow.com/cinemas/CHEN/pvr-grand-mall-velachery/buytickets/PGMV/",
    "Cinepolis BSR Mall OMR Thoraipakkam": "https://in.bookmyshow.com/cinemas/CHEN/cinepolis-bsr-mall-omr-thoraipakkam/buytickets/CBMC/",
}

TICKET_TIERS = {
    "PVR Grand Mall Velachery": "CLASSIC",
    "Cinepolis BSR Mall OMR Thoraipakkam": "NORMAL",
}

CYCLE_INTERVAL_SECONDS = 15


async def wait_for_page_ready(page):
    """Wait for DOM readiness without requiring every resource to finish."""
    await page.wait_for_load_state(
        "domcontentloaded",
        timeout=10000
    )

    try:
        await page.wait_for_load_state("networkidle", timeout=8000)
    except Exception:
        pass

    await page.wait_for_timeout(1500)


async def is_access_blocked(page):
    """Detect access-denied / Cloudflare pages and stop parsing them."""
    try:
        title = (await page.title()).lower()
        body = (await page.locator("body").inner_text(timeout=3000)).lower()
        indicators = (
            "cloudflare",
            "attention required",
            "access denied",
            "verify you are human",
            "checking your browser",
        )
        return any(item in title or item in body for item in indicators)
    except Exception:
        return True


# ==========================================
# CLI ARGUMENT PARSER (Headless Option)
# ==========================================
def parse_arguments():
    """Parses CLI arguments allowing explicit --headless or --no-headless flags."""
    parser = argparse.ArgumentParser(description="BookMyShow Ticket Monitoring Automation")

    # Read environment variable default if present, else default to False (Headed for debugging)
    env_headless_default = os.getenv("HEADLESS", "False").lower() == "true"

    parser.add_argument(
        "--headless",
        action=argparse.BooleanOptionalAction,
        default=env_headless_default,
        help="Run browser in headless background mode (default: --no-headless)."
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run one complete scan cycle and exit."
    )
    return parser.parse_args()


# ==========================================
# FILE & AUDIT FUNCTIONS
# ==========================================
async def init_csv_files():
    """Initializes CSV audit logs with headers if missing."""
    async with FILE_LOCK:
        if not os.path.exists(ALL_LOGS_CSV):
            with open(ALL_LOGS_CSV, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["Timestamp", "Cycle", "Theatre", "Date", "Movie", "Showtime", "Status"])



async def get_last_cycle_from_csv():
    """Reads cycle count from CSV to preserve execution sequence."""
    async with FILE_LOCK:
        if not os.path.exists(ALL_LOGS_CSV):
            return 0
        try:
            with open(ALL_LOGS_CSV, "r", encoding="utf-8") as f:
                reader = list(csv.reader(f))
                if len(reader) <= 1:
                    return 0
                for row in reversed(reader):
                    if row and len(row) > 1 and row[1].isdigit():
                        return int(row[1])
        except Exception:
            pass
        return 0




async def log_to_all_csv(cycle_no, theatre, show_date, movie, showtime, status):
    """Logs cycle executions to 60rs_tickets.csv."""
    timestamp = time.strftime('%Y-%m-%d %H:%M:%S')
    async with FILE_LOCK:
        try:
            with open(ALL_LOGS_CSV, "a", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow([timestamp, cycle_no, theatre, show_date, movie, showtime, status])
        except Exception as e:
            print(f"❌ Failed writing record to {ALL_LOGS_CSV}: {e}")




# ==========================================
# NOTIFICATION SYSTEM
# ==========================================




# ==========================================
# PLAYWRIGHT DOM HELPER FUNCTIONS
# ==========================================
async def check_bms_cinema_error(page):
    """Checks for BookMyShow connectivity failure indicators."""
    try:
        error_count = await page.locator(
            "xpath=//span[contains(text(), 'connectivity issue with the cinema')] | //img[contains(@src, 'api-failure')]"
        ).count()
        return error_count > 0
    except Exception:
        return False


async def bypass_age_or_terms_popup(page):
    """Dismisses overlay dialogs (age warnings, T&C modals, seat count pickers)."""
    popup_xpaths = [
        "//div[@aria-label='Continue']",
        "//div[@aria-label='Proceed']",
        "//button[contains(translate(text(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'proceed')]",
        "//button[contains(translate(text(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'accept')]",
        "//button[contains(translate(text(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'continue')]",
        "//button[contains(text(), 'Select Seats')]",
        "//div[contains(text(), 'Select Seats')]",
        "//li[text()='2']"  # Choose 2 seats on seat quantity modal
    ]
    for xpath in popup_xpaths:
        try:
            buttons = page.locator(f"xpath={xpath}")
            count = await buttons.count()
            for i in range(count):
                btn = buttons.nth(i)
                if await btn.is_visible(timeout=1000):
                    await btn.click(force=True)
                    await page.wait_for_timeout(400)
        except Exception:
            continue


async def wait_for_loading_overlay_to_disappear(page, max_wait=15000):
    """Blocks execution until the seat grid loader vanishes."""
    try:
        loading_locator = page.locator("xpath=//div[contains(text(), 'Please wait, while we load the seats')]")
        await loading_locator.wait_for(state="hidden", timeout=max_wait)
    except Exception:
        pass


# ==========================================
# SHOW HARVESTING & DISCOVERY
# ==========================================

async def extract_shows_from_active_page(
    page, theatre_name, date_display, date_id, target_url, cycle_no
):
    """Extract complete grid data and match each showtime to its exact movie row."""

    collected_shows = []
    seen_show_keys = set()

    grid = page.locator(".ReactVirtualized__Grid").first
    await grid.wait_for(state="visible", timeout=20000)
    await page.wait_for_timeout(1500)

    data = await grid.evaluate("""el => {
        const inner = el.querySelector(
            '.ReactVirtualized__Grid__innerScrollContainer'
        );

        if (!inner) {
            return {ready: false, reason: 'Missing inner grid'};
        }

        const children = [...inner.children];

        const rows = children.map((row, rowIndex) => {
            const title = row.querySelector("a[href*='/movies/']");
            const language = row.querySelector("a[href*='languages=']");
            const format = title
                ? title.parentElement.querySelector("span")
                : null;

            return {
                row_index: rowIndex,
                title: title?.innerText.trim() || "",
                language: language?.innerText.trim() || "",
                format: format?.innerText.trim() || "",
                times: [...row.querySelectorAll(
                    'div[role="button"][aria-label^="Book "]'
                )].map(button => button.getAttribute("aria-label") || "")
            };
        });

        return {
            ready: true,
            child_count: children.length,
            grid_scroll_height: el.scrollHeight,
            grid_client_height: el.clientHeight,
            inner_scroll_height: inner.scrollHeight,
            inner_client_height: inner.clientHeight,
            rows: rows
        };
    }""")

    if not data.get("ready"):
        raise RuntimeError("Grid inner container is missing")

    rows = data.get("rows", [])

    if not rows:
        raise RuntimeError("No movie rows found")

    if data["child_count"] != len(rows):
        raise RuntimeError("Grid child count mismatch")

    invalid_rows = [
        row["row_index"]
        for row in rows
        if not row["title"]
    ]

    if invalid_rows:
        raise RuntimeError(
            f"Grid contains unidentified rows: {invalid_rows}"
        )

    # Fail closed if the grid is vertically scrollable.
    # This prevents a partially rendered virtualized grid from being
    # incorrectly treated as a complete date.
    if (
        data["grid_scroll_height"] > data["grid_client_height"] + 2
        or data["inner_scroll_height"] > data["inner_client_height"] + 2
    ):
        raise RuntimeError(
            "Grid has vertical overflow; complete row extraction "
            "cannot be guaranteed."
        )

    print(
        f"📋 GRID VERIFIED | {theatre_name} | {date_display} | "
        f"Rows: {len(rows)} | "
        f"Grid: {data['grid_client_height']}/"
        f"{data['grid_scroll_height']}"
    )

    for row in rows:
        raw_title = row["title"]
        language = row["language"]
        fmt = row["format"].strip().lstrip(",").strip()

        details = " ".join(x for x in (language, fmt) if x)
        full_title = f"{raw_title} ({details})" if details else raw_title

        for label in row["times"]:
            if not label.startswith("Book "):
                raise RuntimeError(
                    f"Invalid showtime label: {label!r}"
                )

            show_time = label.replace("Book ", "", 1).strip()

            if not show_time or ":" not in show_time:
                raise RuntimeError(
                    f"Invalid showtime value: {show_time!r}"
                )

            key = (
                f"{date_id}_{raw_title.upper()}_"
                f"{language.upper()}_{fmt.upper()}_{show_time.upper()}"
            )

            if key in seen_show_keys:
                continue

            seen_show_keys.add(key)

            collected_shows.append({
                "cycle_no": cycle_no,
                "theatre": theatre_name,
                "date_display": date_display,
                "date_id": date_id,
                "movie": full_title,
                "movie_title": raw_title,
                "language": language,
                "format": fmt,
                "time": show_time,
                "target_url": target_url,
                "initial_status": "UNKNOWN",
                "_row_index": row["row_index"]
            })

    if not collected_shows:
        raise RuntimeError("No showtimes extracted from movie grid")

    inner = grid.locator(
        ".ReactVirtualized__Grid__innerScrollContainer"
    )

    for show in collected_shows:
        # Re-discover the row from its identity every time.
        # Never trust a previously stored DOM row index.
        row_locators = inner.locator(":scope > div")
        current_row_count = await row_locators.count()

        matching_rows = []

        for row_index in range(current_row_count):
            candidate = row_locators.nth(row_index)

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
                show["format"].strip().lstrip(",").strip()
            )

            if (
                identity["title"] == show["movie_title"]
                and identity["language"] == show["language"]
                and actual_format == expected_format
            ):
                matching_rows.append(candidate)

        if len(matching_rows) != 1:
            raise RuntimeError(
                "Movie row identity missing or ambiguous: "
                f"{show['movie']} | {show['time']} | "
                f"Matching rows: {len(matching_rows)}"
            )

        candidate_row = matching_rows[0]

        button_locator = candidate_row.locator(
            f'div[role="button"][aria-label="Book {show["time"]}"]'
        )

        button_count = await button_locator.count()

        if button_count != 1:
            raise RuntimeError(
                "Exact showtime button missing or ambiguous: "
                f"{show['movie']} | {show['time']} | "
                f"Buttons found: {button_count}"
            )

        status = await read_tooltip_status(
            page,
            theatre_name,
            show["time"],
            button_locator=button_locator,
            row_identity={
                "title": show["movie_title"],
                "language": show["language"],
                "format": show["format"]
            }
        )

        show["tooltip_status"] = status

        print(
            f"🔎 {theatre_name} | {show['movie']} | "
            f"{show['time']} | {status}"
        )

    print(
        f"✅ Extracted {len(collected_shows)} showtimes | "
        f"{theatre_name} | {date_display}"
    )

    return collected_shows


async def harvest_date_task(browser, date_job, cycle_no):
    """Harvest one date and explicitly report success or failure."""
    theatre_name = date_job["theatre"]
    date_display = date_job["date_display"]
    date_id = date_job["date_id"]
    target_url = date_job["target_url"]

    print(f"🌐 Harvesting {theatre_name} | Date: {date_display}...")
    context = None

    try:
        context = await browser.new_context(
            no_viewport=True,
            locale="en-IN",
            timezone_id="Asia/Kolkata",
            extra_http_headers={"Accept-Language": "en-IN,en;q=0.9"}
        )

        page = await context.new_page()
        response = await page.goto(
            target_url, wait_until="domcontentloaded", timeout=30000
        )

        if response is None:
            raise RuntimeError("No HTTP response received")

        if response.status >= 400:
            raise RuntimeError(f"HTTP error: {response.status}")

        await wait_for_page_ready(page)

        if await is_access_blocked(page):
            raise RuntimeError("Access blocked or verification page detected")

        collected_shows = await extract_shows_from_active_page(
            page, theatre_name, date_display, date_id,
            target_url, cycle_no
        )

        print(
            f"✅ Harvest successful: {len(collected_shows)} showtimes | "
            f"{date_display}"
        )
        return collected_shows, True

    except Exception as e:
        print(
            f"⛔ DATE SCAN FAILED | {theatre_name} | "
            f"{date_display}: {e}"
        )
        return [], False

    finally:
        if context:
            await context.close()


async def discover_and_harvest_all_dates(browser, base_url, theatre_name, cycle_no):
    """Discover all active dates and report whether the complete sweep succeeded."""
    print(f"\n🔎 Scanning active dates for {theatre_name}...")

    discovery_context = None
    all_date_jobs = []
    discovery_success = False

    try:
        discovery_context = await browser.new_context(
            no_viewport=True,
            locale="en-IN",
            timezone_id="Asia/Kolkata",
            extra_http_headers={"Accept-Language": "en-IN,en;q=0.9"}
        )

        discovery_page = await discovery_context.new_page()
        response = await discovery_page.goto(
            base_url, wait_until="load", timeout=30000
        )

        if response is None:
            raise RuntimeError("No HTTP response during date discovery")

        if response.status >= 400:
            headers = await response.all_headers()
            try:
                page_title = await discovery_page.title()
            except Exception:
                page_title = "unavailable"
            try:
                body_preview = (await discovery_page.locator("body").inner_text(timeout=3000))[:400]
            except Exception:
                body_preview = "unavailable"
            print(
                "🚧 BMS response diagnostics | "
                f"status={response.status} | url={response.url} | "
                f"server={headers.get('server', 'n/a')} | "
                f"cf-ray={headers.get('cf-ray', 'n/a')} | "
                f"content-type={headers.get('content-type', 'n/a')} | "
                f"title={page_title!r} | body={body_preview!r}"
            )
            raise RuntimeError(f"HTTP error during discovery: {response.status}")

        await wait_for_page_ready(discovery_page)

        if await is_access_blocked(discovery_page):
            raise RuntimeError("Access blocked during date discovery")

        await discovery_page.wait_for_selector(
            "div[role='button'][aria-pressed]",
            timeout=20000
        )

        date_buttons = await discovery_page.locator(
            "div[role='button'][aria-pressed]"
        ).all()

        today = datetime.now().date()
        previous_date = None
        clean_base = base_url.rstrip("/")

        for btn in date_buttons:
            if not await btn.is_visible():
                continue

            if await btn.get_attribute("aria-disabled") == "true":
                continue

            spans = await btn.locator("span").all_inner_texts()

            # Ignore non-calendar controls such as Details and Favourite.
            if len(spans) != 3:
                continue

            try:
                date_num = int(spans[1].strip())
                month_str = spans[2].strip().title()
                month_num = datetime.strptime(month_str, "%b").month

                year = today.year
                candidate = datetime(year, month_num, date_num).date()

                if previous_date and candidate < previous_date:
                    year += 1
                    candidate = datetime(year, month_num, date_num).date()

            except (ValueError, TypeError) as e:
                print(
                    f"⚠️ Skipping invalid date button: {spans!r} | {e}"
                )
                continue

            if candidate < today:
                continue

            date_id = candidate.strftime("%Y%m%d")
            target_url = f"{clean_base}/{date_id}"
            display_label = candidate.strftime("%d %b")

            if candidate == today:
                display_label += " (Today)"

            all_date_jobs.append({
                "theatre": theatre_name,
                "date_id": date_id,
                "date_display": display_label,
                "target_url": target_url
            })

            previous_date = candidate

        if not all_date_jobs:
            raise RuntimeError("No active future/current dates discovered")

        discovery_success = True

    except Exception as e:
        print(f"⛔ DATE DISCOVERY FAILED | {theatre_name}: {e}")

    finally:
        if discovery_context:
            await discovery_context.close()

    if not discovery_success:
        return [], False

    print(
        f"📅 Discovered {len(all_date_jobs)} active date(s) "
        f"for {theatre_name}."
    )

    all_harvested_shows = []
    all_dates_successful = True

    for index, job in enumerate(all_date_jobs, start=1):
        show_list, date_success = await harvest_date_task(
            browser, job, cycle_no
        )

        if date_success:
            all_harvested_shows.extend(show_list)
        else:
            all_dates_successful = False
            print(
                f"⚠️ INCOMPLETE: {job['date_display']} failed. "
                "This theatre sweep cannot be synced."
            )

        if index < len(all_date_jobs):
            await asyncio.sleep(5)

    print(
        f"📊 {theatre_name}: {len(all_harvested_shows)} showtimes collected | "
        f"Complete: {all_dates_successful}"
    )

    return all_harvested_shows, all_dates_successful


# ==========================================
# WORKER TASK PROCESSING
# ==========================================
async def process_single_show_worker(worker_id, browser, show_queue):
    """Disabled legacy click-based worker. Use the read-only hover scanner."""
    raise RuntimeError(
        "Legacy click-based worker is disabled. "
        "Use discover_and_harvest_all_dates() instead."
    )

    while True:
        job = await show_queue.get()
        if job is None:
            show_queue.task_done()
            break

        try:
            cycle_no = job["cycle_no"]
            theatre_name = job["theatre"]
            date_display = job["date_display"]
            movie_name = job["movie"]
            show_time = job["time"]
            target_url = job["target_url"]
            initial_status = job.get("initial_status", "AVAILABLE")

            show_key = f"{theatre_name} - {date_display} - {movie_name} - {show_time}"
            target_tier = "NORMAL" if "Cinepolis" in theatre_name else "CLASSIC"

            if initial_status == "SOLD OUT":
                print(f"⏩ [Worker {worker_id} | Cycle {cycle_no}] {show_key} -> SOLD OUT (Skipping modal inspection)")
                await log_to_all_csv(cycle_no, theatre_name, date_display, movie_name, show_time, "SOLD OUT")
                continue

            context = None
            try:
                context = await browser.new_context(
                    no_viewport=True,
                            locale="en-IN",
                    timezone_id="Asia/Kolkata",
                    extra_http_headers={"Accept-Language": "en-IN,en;q=0.9"}
                )
                page = await context.new_page()

                await page.goto(target_url, wait_until="domcontentloaded", timeout=30000)

                if await check_bms_cinema_error(page):
                    print(f"⚠️ [ERROR] Connectivity error page encountered for {show_key}.")
                    await log_to_all_csv(cycle_no, theatre_name, date_display, movie_name, show_time, "ERROR")
                    continue

                click_xpath = f"//div[@role='button' and @aria-label='Book {show_time}']"
                show_button = page.locator(f"xpath={click_xpath}").first

                if await show_button.count() == 0:
                    clean_time = show_time.split()[0]
                    fallback_xpath = f"//div[@role='button' and .//span[contains(text(), '{clean_time}')]]"
                    show_button = page.locator(f"xpath={fallback_xpath}").first

                try:
                    await show_button.wait_for(state="visible", timeout=8000)
                    await show_button.scroll_into_view_if_needed()
                    await show_button.click(force=True)
                except Exception:
                    await show_button.click(force=True)

                await bypass_age_or_terms_popup(page)
                await wait_for_loading_overlay_to_disappear(page, max_wait=15000)

                if await check_bms_cinema_error(page):
                    print(f"⚠️ [ERROR] Cinema error state triggered for {show_key}.")
                    await log_to_all_csv(cycle_no, theatre_name, date_display, movie_name, show_time, "ERROR")
                    continue

                popup_found = False
                seat_layout_selectors = (
                    "//span[contains(text(), 'How many seats?')]"
                    " | //p[contains(text(), 'CLASSIC')]"
                    " | //p[contains(text(), 'PRIME')]"
                    " | //p[contains(text(), 'NORMAL')]"
                    " | //div[@id='seatLayout']"
                    " | //canvas"
                )

                for _ in range(12):
                    elements = page.locator(f"xpath={seat_layout_selectors}")
                    if await elements.count() > 0:
                        popup_found = True
                        break
                    await page.wait_for_timeout(1000)

                if not popup_found:
                    print(f"⏳ [PENDING] Seat layout failed to render in time for {show_key}.")
                    await log_to_all_csv(cycle_no, theatre_name, date_display, movie_name, show_time, "PENDING")
                    continue

                tier_xpath = (
                    f"//p[translate(text(), 'abcdefghijklmnopqrstuvwxyz', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ')='{target_tier}']"
                    f"/following-sibling::p[contains(@class, 'hXDhnD')] | "
                    f"//p[translate(text(), 'abcdefghijklmnopqrstuvwxyz', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ')='{target_tier}']"
                    f"/parent::div//p[last()]"
                )

                status_elements = page.locator(f"xpath={tier_xpath}")
                status_upper = initial_status
                if await status_elements.count() > 0:
                    raw_text = await status_elements.first.inner_text()
                    if raw_text.strip():
                        status_upper = raw_text.strip().upper()

                print(f"🔍 [Worker {worker_id} | Cycle {cycle_no}] {theatre_name} | {date_display} | {movie_name} ({show_time}) -> {target_tier}: {status_upper}")

                # Log current state to CSV history AFTER checking previous status
                await log_to_all_csv(cycle_no, theatre_name, date_display, movie_name, show_time, status_upper)

            except Exception as e:
                print(f"❌ [Worker {worker_id} | Cycle {cycle_no}] Task error on {show_key}: {e}")
                await log_to_all_csv(cycle_no, theatre_name, date_display, movie_name, show_time, "ERROR")
            finally:
                if context:
                    try:
                        await context.close()
                    except Exception:
                        pass
        finally:
            show_queue.task_done()


# ==========================================
# MAIN EXECUTION ENTRY
# ==========================================
async def main():
    args = parse_arguments()
    headless_mode = args.headless

    # New database-backed scanner does not depend on legacy CSV logs.
    cycle = 1

    requested_cinema = os.getenv("SCAN_CINEMA", "").strip()
    if requested_cinema:
        if requested_cinema not in URLS:
            raise SystemExit(
                f"Unknown SCAN_CINEMA={requested_cinema!r}. "
                f"Valid values: {', '.join(URLS)}"
            )
        cinemas_to_scan = {requested_cinema: URLS[requested_cinema]}
    else:
        cinemas_to_scan = URLS

    print(f"🎯 Selected cinemas: {', '.join(cinemas_to_scan)}")
    print(f"⚙️ Script Engine Started (Playwright Async). Next Cycle: {cycle}")
    print(f"🖥️ Browser Execution Mode: {'Headless (Hidden/Background)' if headless_mode else 'Headed (Visual GUI Enabled)'}")

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=headless_mode
        )

        try:
            while True:
                print(f"\n=================== 🚀 STARTING CYCLE #{cycle} ===================")

                for theatre_name, base_url in cinemas_to_scan.items():
                    all_shows, scan_complete = await discover_and_harvest_all_dates(
                        browser, base_url, theatre_name, cycle
                    )

                    print(
                        f"📊 Total shows harvested: {len(all_shows)} "
                        f"showtimes for {theatre_name}."
                    )

                    if not scan_complete:
                        print(
                            f"⛔ DATABASE SYNC SKIPPED | {theatre_name} | "
                            "Incomplete scan detected."
                        )
                        continue

                    if all_shows:
                        try:
                            saved_records = sync_discovered_shows(
                                all_shows,
                                base_url,
                                ticket_tier=TICKET_TIERS[theatre_name],
                                return_records=True
                            )

                            updated_count = 0
                            unknown_count = 0
                            unchanged_count = 0

                            with get_connection() as connection:
                                for record in saved_records:
                                    status = record.get("tooltip_status", "UNKNOWN")

                                    if status == "UNKNOWN":
                                        unknown_count += 1
                                        continue

                                    result = update_show_status(
                                        connection,
                                        record["show_id"],
                                        status
                                    )

                                    if result["changed"]:
                                        updated_count += 1
                                    else:
                                        unchanged_count += 1

                            print(
                                f"💾 Database sync completed | "
                                f"Records: {len(saved_records)} | "
                                f"Changed: {updated_count} | "
                                f"Unchanged: {unchanged_count} | "
                                f"UNKNOWN skipped: {unknown_count}"
                            )

                        except Exception as exc:
                            print(
                                f"❌ DATABASE SYNC FAILED | {theatre_name} | "
                                f"{type(exc).__name__}: {exc}"
                            )
                            print(
                                f"⛔ This theatre's sync was not completed. "
                                f"Continuing to the next theatre."
                            )
                    else:
                        print(
                            f"ℹ️ Complete scan but no showtimes found for "
                            f"{theatre_name}. Database sync skipped."
                        )

                print(f"=================== 🏁 COMPLETED CYCLE #{cycle} ===================")

                if args.once:
                    print("One-time scan completed. Exiting.")
                    break

                print(f"Cycle completed. Waiting {CYCLE_INTERVAL_SECONDS} seconds before the next sweep...")
                cycle += 1
                await asyncio.sleep(CYCLE_INTERVAL_SECONDS)

        except KeyboardInterrupt:
            print("\n🛑 Execution interrupted by user.")
        finally:
            await browser.close()


if __name__ == "__main__":
    asyncio.run(main())