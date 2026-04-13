from __future__ import annotations

import argparse
import csv
import getpass
import logging
import re
from dataclasses import dataclass
from pathlib import Path

from bs4 import BeautifulSoup
from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError, sync_playwright


logger = logging.getLogger(__name__)


DEFAULT_TEAM_CODE = "ilfmca"
DEFAULT_OUTPUT_PATH = Path("results/gomotion_myrecords.csv")
LOGIN_URL = "https://user.sportngin.com/users/sign_in"

MEMBER_ID_RE = re.compile(r"onMember\((\d+)\)")
MEET_ID_RE = re.compile(r"onMeetView\((\d+)\)")


@dataclass(frozen=True)
class Member:
    member_id: str
    member_name: str


@dataclass(frozen=True)
class ResultRow:
    member_id: str
    athlete_name: str
    event_name: str
    trial_time: str
    prelim_time: str
    finals_time: str
    place: str
    points: str
    event_age_current: str
    date_of_swim: str
    meet_name: str
    meet_id: str


def normalize_athlete_name(value: str) -> str:
    text = " ".join((value or "").split())
    if not text:
        return ""

    if "," in text:
        last_name, given_names = text.split(",", 1)
        given_tokens = [token for token in given_names.strip().split() if token]
        if not given_tokens:
            return last_name.strip()
        return f"{last_name.strip()}, {given_tokens[0]}"

    tokens = text.split()
    if len(tokens) <= 2:
        return text
    return f"{tokens[0]} {tokens[-1]}"


def build_myrecords_url(team_code: str) -> str:
    return f"https://www.gomotionapp.com/MyRecords.jsp?use-empty-layout=true&team={team_code}"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export swimmer results from the GoMotion My Results page.")
    parser.add_argument("--user", help="SportsEngine username/email for login")
    parser.add_argument("--password", help="SportsEngine password")
    parser.add_argument("--team", default=DEFAULT_TEAM_CODE, help=f"GoMotion team code (default: {DEFAULT_TEAM_CODE})")
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help=f"CSV output path (default: {DEFAULT_OUTPUT_PATH})",
    )
    parser.add_argument("--headful", action="store_true", help="Run browser in headed mode")
    return parser.parse_args()


def resolve_credentials(args: argparse.Namespace) -> tuple[str, str]:
    user = args.user or input("Username (--user): ").strip()
    password = args.password or getpass.getpass("Password (--password): ")
    if not user:
        raise ValueError("A username is required. Provide --user or enter one at the prompt.")
    if not password:
        raise ValueError("A password is required. Provide --password or enter one at the prompt.")
    return user, password


def fill_first(page: Page, selectors: list[str], value: str) -> None:
    for selector in selectors:
        locator = page.locator(selector)
        if locator.count() == 0:
            continue
        locator.first.fill(value)
        return
    raise RuntimeError(f"Could not find an input field matching selectors: {selectors}")


def has_any_selector(page: Page, selectors: list[str]) -> bool:
    return any(page.locator(selector).count() > 0 for selector in selectors)


def click_first(page: Page, selectors: list[str]) -> None:
    for selector in selectors:
        locator = page.locator(selector)
        if locator.count() == 0:
            continue
        locator.first.click()
        return
    raise RuntimeError("Could not find login submit button")


def login(page: Page, *, user: str, password: str, team_code: str) -> None:
    target_url = build_myrecords_url(team_code)
    page.goto(target_url, wait_until="domcontentloaded")

    username_selectors = [
        "input[name='user[login]']",
        "input#user_login",
        "input[type='email']",
        "input[name='email']",
        "input#email",
        "input[name='username']",
    ]
    password_selectors = [
        "input[name='user[password]']",
        "input#user_password",
        "input[type='password']",
        "input[name='password']",
        "input#password",
    ]
    submit_selectors = [
        "button[type='submit']",
        "input[type='submit']",
        "button:has-text('Continue')",
        "button:has-text('Sign In')",
        "button:has-text('Log In')",
    ]

    if "sign_in" in page.url or has_any_selector(page, username_selectors + password_selectors):
        if "sign_in" not in page.url and not has_any_selector(page, username_selectors + password_selectors):
            page.goto(LOGIN_URL, wait_until="domcontentloaded")

        # Step 1: username / login identifier.
        if has_any_selector(page, username_selectors):
            fill_first(page, username_selectors, user)
            # Some accounts use a Continue step before password appears.
            if not has_any_selector(page, password_selectors):
                click_first(page, submit_selectors)
                page.wait_for_timeout(1000)

        # Step 2: password and submit.
        if has_any_selector(page, password_selectors):
            fill_first(page, password_selectors, password)
            click_first(page, submit_selectors)

            try:
                page.wait_for_url("**/gomotionapp.com/**", timeout=30000)
            except PlaywrightTimeoutError:
                # Some accounts complete login flow without navigating to gomotion until we request it.
                pass
        elif "sign_in" in page.url:
            raise RuntimeError(
                "Reached sign-in page, but password field was not available after entering username. "
                "The account may need extra verification or the username may be invalid."
            )

    page.goto(target_url, wait_until="networkidle")
    if page.locator("form#searchForm").count() == 0:
        raise RuntimeError("Login did not reach MyRecords page; search form was not found.")


def extract_members(html: str) -> list[Member]:
    soup = BeautifulSoup(html, "html.parser")
    select = soup.find("select", attrs={"name": "memberid"})
    if select is None:
        return []

    members: list[Member] = []
    for option in select.find_all("option"):
        value = (option.get("value") or "").strip()
        if not value or value == "-1":
            continue
        name = normalize_athlete_name(option.get_text(" ", strip=True))
        if not name or name == "--SELECT--":
            continue
        members.append(Member(member_id=value, member_name=name))
    return members


def extract_form_defaults(page: Page) -> tuple[str, dict[str, str]]:
    payload = page.evaluate(
        """
        () => {
          const form = document.querySelector('form#searchForm');
          if (!form) {
            return null;
          }
          const out = {};
          for (const [key, value] of new FormData(form).entries()) {
            out[key] = String(value);
          }
          return {
            action: form.getAttribute('action') || window.location.href,
            payload: out,
          };
        }
        """
    )
    if not payload:
        raise RuntimeError("Could not read default form values from MyRecords page.")
    action = payload["action"]
    defaults = payload["payload"]
    return action, defaults


def parse_results_html(html: str, *, fallback_member_name: str, fallback_member_id: str) -> list[ResultRow]:
    soup = BeautifulSoup(html, "html.parser")
    rows: list[ResultRow] = []
    for tr in soup.find_all("tr"):
        cells = tr.find_all("td")
        if len(cells) < 10:
            continue

        member_link = tr.find("a", href=MEMBER_ID_RE)
        meet_link = tr.find("a", href=MEET_ID_RE)
        if member_link is None or meet_link is None:
            continue

        member_match = MEMBER_ID_RE.search(member_link.get("href") or "")
        meet_match = MEET_ID_RE.search(meet_link.get("href") or "")
        if member_match is None or meet_match is None:
            continue

        text_cells = [" ".join(cell.get_text(" ", strip=True).split()) for cell in cells]
        rows.append(
            ResultRow(
                member_id=member_match.group(1) or fallback_member_id,
            athlete_name=normalize_athlete_name(text_cells[0] or fallback_member_name),
                event_name=text_cells[1],
                trial_time=text_cells[2],
                prelim_time=text_cells[3],
                finals_time=text_cells[4],
                place=text_cells[5],
                points=text_cells[6],
                event_age_current=text_cells[7],
                date_of_swim=text_cells[8],
                meet_name=text_cells[9],
                meet_id=meet_match.group(1),
            )
        )
    return rows


def fetch_member_results(page: Page, *, action: str, payload_defaults: dict[str, str], member: Member) -> list[ResultRow]:
    search_url = action
    if search_url.startswith("/"):
        search_url = f"https://www.gomotionapp.com{search_url}"
    if "displayAll=" not in search_url:
        search_url = f"{search_url}&displayAll=0" if "?" in search_url else f"{search_url}?displayAll=0"

    payload = dict(payload_defaults)
    payload["memberid"] = member.member_id

    response = page.context.request.post(
        search_url,
        form=payload,
        headers={
            "Origin": "https://www.gomotionapp.com",
            "Referer": search_url,
        },
    )
    if not response.ok:
        raise RuntimeError(f"Failed to fetch results for member {member.member_id} ({response.status})")
    return parse_results_html(response.text(), fallback_member_name=member.member_name, fallback_member_id=member.member_id)


def write_rows(path: Path, rows: list[ResultRow]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as csvfile:
        writer = csv.DictWriter(
            csvfile,
            fieldnames=[
                "member_id",
                "athlete_name",
                "event_name",
                "trial_time",
                "prelim_time",
                "finals_time",
                "place",
                "points",
                "event_age_current",
                "date_of_swim",
                "meet_name",
                "meet_id",
            ],
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    "member_id": row.member_id,
                    "athlete_name": row.athlete_name,
                    "event_name": row.event_name,
                    "trial_time": row.trial_time,
                    "prelim_time": row.prelim_time,
                    "finals_time": row.finals_time,
                    "place": row.place,
                    "points": row.points,
                    "event_age_current": row.event_age_current,
                    "date_of_swim": row.date_of_swim,
                    "meet_name": row.meet_name,
                    "meet_id": row.meet_id,
                }
            )


def run(*, user: str, password: str, team_code: str, output_path: Path, headful: bool) -> int:
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=not headful)
        context = browser.new_context()
        page = context.new_page()
        try:
            login(page, user=user, password=password, team_code=team_code)
            members = extract_members(page.content())
            if not members:
                raise RuntimeError("No swimmers were found in the member selector.")

            action, payload_defaults = extract_form_defaults(page)

            all_rows: list[ResultRow] = []
            for idx, member in enumerate(members, start=1):
                logger.info("[%s/%s] Fetching results for %s (%s)", idx, len(members), member.member_name, member.member_id)
                rows = fetch_member_results(page, action=action, payload_defaults=payload_defaults, member=member)
                all_rows.extend(rows)

            write_rows(output_path, all_rows)
            logger.info("Wrote %s rows to %s", len(all_rows), output_path)
            return 0
        finally:
            context.close()
            browser.close()


def main() -> int:
    args = parse_args()
    user, password = resolve_credentials(args)
    return run(
        user=user,
        password=password,
        team_code=args.team,
        output_path=args.output,
        headful=args.headful,
    )


if __name__ == "__main__":
    raise SystemExit(main())