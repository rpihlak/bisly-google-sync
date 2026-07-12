import calendar
from datetime import date
import gspread
import os
import requests
from typing import TypedDict


def bisly_log_in(username: str, password: str) -> requests.Session:
    session = requests.Session()

    url = "https://griffin.bisly.io/v2/login"
    payload = {"username": username, "password": password}
    response = session.post(url, json=payload)
    response.raise_for_status()

    token = response.json()["response"]["token"]
    session.headers.update({"authorization": token})

    return session


class MeterReading(TypedDict):
    date: str
    serial: str
    value: float


def get_month_end_date(year: int, month: int) -> date:
    day = calendar.monthrange(year, month)[1]
    return date(year, month, day)


def format_date(d: date) -> str:
    return f"{d.month}/{d.day}/{d.year}"


def bisly_query_meter_readings(session: requests.Session, meter_serials: list[str]) -> list[MeterReading]:
    url = "https://api.bisly.cloud/operations-server/api/meters/readings"
    response = session.get(url)
    response.raise_for_status()

    today = date.today()
    readings: list[dict] = []
    for record in response.json()["records"]:
        if record["serial"] not in meter_serials:
            continue

        for measurement in record["measurements"]:
            year = measurement["year"]
            month = measurement["month"]

            # Skip the current month as it's not closed
            if year == today.year and month == today.month:
                continue

            readings.append({
                "date": get_month_end_date(year, month),
                "serial": record["serial"],
                "value": measurement["value"]
            })

    readings.sort(key=lambda r: (r["date"], r["serial"]))
    formatted_readings: list[MeterReading] = [
        {**r, "date": format_date(r['date'])} for r in readings
    ]

    return formatted_readings


def google_append_meter_readings(spreadsheet_key: str, readings: list[MeterReading]) -> list[tuple[str, str, float]]:
    client = gspread.service_account(filename="service_account.json")
    worksheet = client.open_by_key(spreadsheet_key).worksheets()[0]

    existing_rows = worksheet.get_all_values()
    existing_date_serial_pairs: set[tuple[str, str]] = set()

    # Skip the header row
    for row in existing_rows[1:]:
        existing_date_serial_pairs.add((row[0], row[1]))

    new_rows: list[tuple[str, str, float]] = []
    for reading in readings:
        pair = (reading["date"], reading["serial"])
        if pair not in existing_date_serial_pairs:
            new_rows.append((*pair, reading["value"]))

    if new_rows:
        worksheet.append_rows(new_rows, value_input_option="USER_ENTERED")

    return new_rows


def main():
    bisly_username = os.environ["BISLY_USERNAME"]
    bisly_password = os.environ["BISLY_PASSWORD"]
    meter_serials = os.environ["METER_SERIALS"].split(",")

    bisly_session = bisly_log_in(bisly_username, bisly_password)
    meter_readings = bisly_query_meter_readings(bisly_session, meter_serials)
    print(f"[Bisly] Received {len(meter_readings)} meter reading(s)")

    google_spreadsheet_key = os.environ["GOOGLE_SPREADSHEET_KEY"]

    added_meter_readings = google_append_meter_readings(
        google_spreadsheet_key,
        meter_readings
    )
    print(f"[Google] Added {len(added_meter_readings)} meter reading(s)")


if __name__ == "__main__":
    main()
