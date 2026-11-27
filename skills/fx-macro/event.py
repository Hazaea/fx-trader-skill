"""Combine a sourced policy event and a completed FX price window into one as-of brief."""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import re
import shutil
import subprocess
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlparse

BANKS = {
    "Fed": "federalreserve.gov", "ECB": "ecb.europa.eu",
    "BoE": "bankofengland.co.uk", "BoJ": "boj.or.jp",
}
DEMO = Path(__file__).parent / "examples" / "ecb-2024-06-06.json"
MINUTE = timedelta(minutes=1)


def instant(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("timestamp requires Z or a UTC offset")
    return result.astimezone(timezone.utc)


def source(record, domain=None):
    url = urlparse(record["source"])
    host = url.hostname or ""
    if url.scheme != "https" or not host:
        raise ValueError("sourced evidence requires an HTTPS URL")
    if domain and host != domain and not host.endswith("." + domain):
        raise ValueError("release URL does not match the issuer")
    return record["source"]


def number(value):
    result = Decimal(str(value))
    if not result.is_finite():
        raise ValueError("expected a finite number")
    return result


def fact(event, release):
    if event["kind"] == "policy_action":
        if release["stage"] not in {"remark", "proposal", "signed", "in_force", "withdrawn"}:
            raise ValueError("unknown policy action stage")
        source(release)
        if event["issuer"] == "US President" and release["stage"] in {"signed", "in_force", "withdrawn"}:
            host = urlparse(release["source"]).hostname
            official = ("whitehouse.gov", "federalregister.gov", "govinfo.gov")
            if not any(host == d or host.endswith("." + d) for d in official):
                raise ValueError("use the official US action text for this stage")
        result = {k: release[k] for k in ("available_at", "stage", "summary", "source")}
        if "effective_date" in release:
            result["effective_date"] = release["effective_date"]
        return result
    if event["kind"] != "rate_decision" or event["issuer"] not in BANKS:
        raise ValueError("unsupported event kind or rate setter")
    source(release, BANKS[event["issuer"]])
    change = (number(release["announced_pct"]) - number(release["previous_pct"])) * 100
    return {**release, "change_bp": float(change)}


def brief(event, cutoff):
    scheduled = instant(event["scheduled_at"]) if event.get("scheduled_at") else None
    release = event.get("release")
    released = instant(release["available_at"]) if release else None
    if scheduled is None and (released is None or cutoff < released):
        return {"as_of": cutoff.isoformat(), "phase": "no_public_event", "decision": None,
                "expectation": None, "surprise": None, "sentiment": []}
    preview = event.get("expectation")
    report = {
        "event": event["id"], "issuer": event["issuer"], "instrument": event["instrument"],
        "as_of": cutoff.isoformat(), "scheduled_at": event.get("scheduled_at"),
        "phase": "upcoming" if scheduled and cutoff < scheduled else "awaiting_release",
        "expectation": None, "decision": None, "surprise": None, "sentiment": [],
    }
    if preview and instant(preview["available_at"]) <= cutoff and instant(preview["available_at"]) < (released or scheduled):
        source(preview)
        if preview["basis"] not in {"market_pricing_report", "market_implied", "analyst_forecast", "survey"}:
            raise ValueError("unrecognized expectation basis")
        if preview["precision"] not in {"exact", "approximate"}:
            raise ValueError("unrecognized expectation precision")
        report["expectation"] = preview
    for record in event.get("sentiment", []):
        if instant(record["available_at"]) <= cutoff:
            source(record)
            report["sentiment"].append(record)
    if not released or cutoff < released:
        return report
    report["phase"] = "released"
    decision = report["decision"] = fact(event, release)
    prior = report["expectation"]
    if prior and event["kind"] == "rate_decision" and prior["measure"] == decision["measure"]:
        difference = number(decision["change_bp"]) - number(prior["expected_change_bp"])
        field = "estimated_difference_bp" if prior["precision"] == "approximate" else "difference_bp"
        report["surprise"] = {"versus": prior["basis"], field: float(difference),
                              "precision": prior["precision"], "source": prior["source"]}
    return report


def reaction(rows, symbol, released, minutes):
    """Use only closes with bar end <= horizon. Never bridge missing minutes."""
    if released.second or released.microsecond:
        return {"status": "release_not_minute_aligned"}
    start = released - MINUTE
    last = released + (minutes - 1) * MINUTE
    closes = {}
    for row in rows:
        stamp = datetime.strptime(row["DateTime"], "%m/%d/%Y %H:%M:%S.%f").replace(tzinfo=timezone.utc)
        if not start <= stamp <= last:
            continue
        bid, ask = number(row["BidClose"]), number(row["AskClose"])
        if bid <= 0 or bid > ask or stamp in closes or stamp.second or stamp.microsecond:
            raise ValueError("invalid or duplicate minute quote")
        closes[stamp] = (bid + ask) / 2
    if len(closes) != minutes + 1:
        return {"status": "incomplete_bars", "required": minutes + 1, "found": len(closes)}
    before, after = closes[start], closes[last]
    step = Decimal("0.01" if symbol.endswith("JPY") else "0.0001")
    return {"status": "observed", "minutes": minutes, "mid_before": str(before),
            "mid_after": str(after), "change_pips": float((after - before) / step)}


@contextmanager
def bars_for(symbol, filename, week):
    if not re.fullmatch(r"[A-Z]{6}", symbol) or symbol[:3] in {"XAU", "XAG"}:
        raise ValueError("FXCM price reader supports FX pairs only")
    if filename:
        path = Path(filename)
        if not path.name.upper().startswith(symbol + "-"):
            raise ValueError("label the local FXCM file SYMBOL-<period>.csv.gz to match the instrument")
        with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as stream:
            yield csv.DictReader(stream), path.name
    else:
        if not re.fullmatch(r"[0-9]{4}/(?:[1-9]|[1-4][0-9]|5[0-3])", week):
            raise ValueError("week must be YYYY/1 through YYYY/53")
        url = f"https://candledata.fxcorporate.com/m1/{symbol}/{week}.csv.gz"
        curl = shutil.which("curl")
        if not curl:
            raise ValueError("curl is required for --fxcm-week; use --bars for a local archive")
        download = subprocess.run([curl, "--fail", "--silent", "--show-error", "--max-time", "30", url],
                                  capture_output=True, check=False)
        if download.returncode:
            raise OSError(download.stderr.decode(errors="replace").strip() or "FXCM download failed")
        with gzip.GzipFile(fileobj=io.BytesIO(download.stdout)) as archive:
            with io.TextIOWrapper(archive, encoding="utf-8-sig", newline="") as stream:
                yield csv.DictReader(stream), url


def run(event, cutoff, minutes, filename=None, week=None):
    if not 1 <= minutes <= 1440:
        raise ValueError("select a window of 1 to 1440 minutes")
    report = brief(event, cutoff)
    decision = report["decision"]
    if decision is None:
        observation = {"status": "awaiting_release"}
    elif event["release"].get("time_precision") != "minute":
        observation = {"status": "release_minute_unverified"}
    elif cutoff < instant(decision["available_at"]) + minutes * MINUTE:
        observation = {"status": "window_not_closed"}
    elif not (filename or week):
        observation = {"status": "no_price_source"}
    else:
        with bars_for(event["instrument"], filename, week) as (rows, origin):
            observation = reaction(rows, event["instrument"], instant(decision["available_at"]), minutes)
            observation["source"] = origin
    report["reaction"] = observation
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--demo", action="store_true", help="Replay the June 2024 ECB decision")
    inputs.add_argument("--event", type=Path, help="Sourced event JSON")
    parser.add_argument("--as-of", required=True, help="ISO timestamp including UTC offset")
    parser.add_argument("--minutes", default=5, type=int)
    prices = parser.add_mutually_exclusive_group()
    prices.add_argument("--bars", help="Local SYMBOL-*.csv.gz with FXCM UTC minute bars")
    prices.add_argument("--fxcm-week", help="Fetch FXCM UTC minute bars for YYYY/week")
    args = parser.parse_args()
    try:
        path = DEMO if args.demo else args.event
        event = json.loads(path.read_text(encoding="utf-8-sig"))
        data = run(event, instant(args.as_of), args.minutes, args.bars, args.fxcm_week)
        print(json.dumps(data, indent=2))
    except (ValueError, InvalidOperation, OSError, KeyError, TypeError, EOFError, csv.Error) as exc:
        parser.exit(2, f"Cannot produce event brief: {exc}\n")


if __name__ == "__main__":
    main()
