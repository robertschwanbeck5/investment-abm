"""Download the raw data behind the calibration in economy.py into data/raw/.

The sources are those cited in the Calibration section of the technical annex.

- The first source is SEC EDGAR XBRL company facts for the eight firms, and for
  CoreWeave (sec2026). The calibration excludes CoreWeave, because its history
  is too short.
- The second source is the XBRL instance documents of the eight firms' quarterly
  and annual reports (10-Q and 10-K), for periods ending from January 2021 to
  September 2026 (sec2026). The company facts leave out facts reported by
  business segment, so the segment data come from these documents.
- The third source is Aswath Damodaran's January 2026 datasets for U.S.
  industries (damodaran2026sales, damodaran2026cash, damodaran2026growth,
  damodaran2026rd, and damodaran2026wacc). These cover revenue multiples, cash,
  historical and expected growth, R&D, and the cost of capital. Each dataset is
  saved both as the Excel file and as the HTML page. build.py reads the HTML
  page, because reading it needs no extra packages.

The SEC asks automated clients to identify themselves in the User-Agent header.
To send your own identification, set SEC_USER_AGENT, for example to "Your Name
your@email". The default is a generic client name. The SEC's filing archive,
which holds the instance documents, refuses requests that do not name a contact.
Downloading the filings therefore requires SEC_USER_AGENT.

Run the script from the repository root:

    python source/calibration/fetch.py           # everything
    python source/calibration/fetch.py filings   # only some parts: facts, damodaran, filings

Then build the tables with ``python source/calibration/build.py``. A run
overwrites the raw files that it downloads. It records the date, size, and
SHA-256 checksum of each file in data/raw/manifest.json, and it keeps the
entries of the parts that it skips. SEC data change as firms file, so a later
run can give different estimates.
"""

from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # The root of the repository.
RAW = ROOT / "data" / "raw"

# Each firm is given as (name, ticker, CIK). CoreWeave is downloaded only to
# document why the calibration leaves it out.
FIRMS = [
    ("Amazon", "AMZN", 1018724),
    ("Alphabet", "GOOGL", 1652044),
    ("Microsoft", "MSFT", 789019),
    ("Nvidia", "NVDA", 1045810),
    ("Meta", "META", 1326801),
    ("Broadcom", "AVGO", 1730168),
    ("Oracle", "ORCL", 1341439),
    ("AMD", "AMD", 2488),
    ("CoreWeave", "CRWV", 1769628),
]
SEC_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/{name}"
ARCHIVES_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{folder}/{document}"

# The firms whose filings are downloaded for segment data. These are the eight
# firms of the calibration, without CoreWeave.
FILING_FIRMS = [firm for firm in FIRMS if firm[0] != "CoreWeave"]
# Reports for periods ending in this range hold every quarter of the five years
# to September 2026 that build.py uses, under the latest segments. They also hold
# the annual figures from which fourth quarters are derived. Amendments (10-K/A
# and 10-Q/A) are left out. The only amendment in range is AMD's 10-K/A for 2025,
# which corrects a few pages of the 10-K filed on the same day.
FILING_FORMS = ("10-Q", "10-K")
FILINGS_FROM = "2021-01-01"
FILINGS_TO = "2026-09-30"

DAMODARAN = ["psdata", "cash", "histgr", "R&D", "wacc"]
DAMODARAN_XLS = "https://pages.stern.nyu.edu/~adamodar/pc/datasets/{name}.xls"
DAMODARAN_HTML = "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/{name}.html"

DEFAULT_USER_AGENT = "investment-abm/1.0 (academic research)"
USER_AGENT = os.environ.get("SEC_USER_AGENT", DEFAULT_USER_AGENT)
TRIES = 3
PARTS = ("facts", "damodaran", "filings")


def get(url: str, check) -> bytes:
    """Return the body at ``url``, and retry until ``check(body)`` passes.

    ``check`` raises a ValueError for a body that is not what was requested,
    such as a cut-off file or an error page.
    """
    request = urllib.request.Request(
        url.replace("&", "%26"),
        headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"},
    )
    for attempt in range(1, TRIES + 1):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                body = response.read()
                expected = response.headers.get("Content-Length")
                encoding = response.headers.get("Content-Encoding")
            if expected is not None and len(body) != int(expected):
                raise ValueError(f"short download ({len(body)} of {expected} bytes)")
            if encoding == "gzip":
                body = gzip.decompress(body)
            check(body)
            return body
        except (OSError, http.client.HTTPException, ValueError, EOFError) as error:
            if attempt == TRIES:
                raise
            print(f"  {type(error).__name__}: {error}; retrying")
        time.sleep(2 * attempt)
    raise AssertionError("unreachable")


def check_facts(cik: int):
    def check(body: bytes) -> None:
        facts = json.loads(body)  # This raises a ValueError on a cut-off file or an error page.
        if int(facts.get("cik", -1)) != cik:
            raise ValueError(f"facts are not for CIK {cik}")

    return check


def check_submissions(cik: int):
    def check(body: bytes) -> None:
        submissions = json.loads(body)
        if int(submissions.get("cik", -1)) != cik or "filings" not in submissions:
            raise ValueError(f"submissions are not for CIK {cik}")

    return check


def check_filing_page(body: bytes) -> None:
    """Check an older page of a firm's filings, which has the same columns as
    ``recent``.
    """
    if "accessionNumber" not in json.loads(body):
        raise ValueError("not a page of filings")


def check_instance(cik: int):
    def check(body: bytes) -> None:
        if not body.lstrip().startswith(b"<?xml") or not re.search(
            rb"</(?:\w+:)?xbrl>\s*$", body[-200:]
        ):
            raise ValueError("not a complete XBRL instance")
        found = re.search(rb"EntityCentralIndexKey[^>]*>\s*(\d+)\s*<", body)
        if found is None or int(found.group(1)) != cik:
            raise ValueError(f"instance is not for CIK {cik}")

    return check


def check_xls(body: bytes) -> None:
    if not body.startswith(bytes.fromhex("D0CF11E0A1B11AE1")):
        raise ValueError("not an Excel file")


def check_html(body: bytes) -> None:
    if b"</table>" not in body.lower():
        raise ValueError("no complete table")


def save(path: Path, body: bytes, url: str, manifest: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    manifest[str(path.relative_to(RAW))] = {
        "url": url,
        "retrieved": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "bytes": len(body),
        "sha256": hashlib.sha256(body).hexdigest(),
    }
    print(f"  {path.relative_to(RAW)}: {len(body):,} bytes")


def select_filings(pages: list[dict]) -> list[dict]:
    """Return the 10-Q and 10-K filings for periods from FILINGS_FROM to
    FILINGS_TO, with the oldest first.

    ``pages`` are filing lists from the submissions API, with one list for each
    column. The pages are the ``recent`` block and any older pages.
    """
    filings = {}
    for page in pages:
        for i, form in enumerate(page["form"]):
            if form in FILING_FORMS and FILINGS_FROM <= page["reportDate"][i] <= FILINGS_TO:
                if not page["isInlineXBRL"][i]:
                    raise ValueError(f"{page['accessionNumber'][i]} is not inline XBRL")
                filings[page["accessionNumber"][i]] = {
                    "accession": page["accessionNumber"][i],
                    "form": form,
                    "report_date": page["reportDate"][i],
                    "document": page["primaryDocument"][i],
                }
    return sorted(filings.values(), key=lambda f: (f["report_date"], f["accession"]))


def filing_list(cik: int) -> list[dict]:
    """Return a firm's filings in range, and read older pages as needed."""
    url = SUBMISSIONS_URL.format(name=f"CIK{cik:010d}.json")
    submissions = json.loads(get(url, check_submissions(cik)))
    pages = [submissions["filings"]["recent"]]
    for older in submissions["filings"]["files"]:
        # A filing is made after its period ends. Therefore, a page of filings made
        # entirely before FILINGS_FROM holds no filing in range.
        if older["filingTo"] >= FILINGS_FROM:
            time.sleep(0.2)
            url = SUBMISSIONS_URL.format(name=older["name"])
            pages.append(json.loads(get(url, check_filing_page)))
    return select_filings(pages)


def instance_url(cik: int, filing: dict, document: str | None = None) -> str:
    """Return the URL of the XBRL instance that the SEC extracts from an inline
    XBRL filing.

    The instance is named after the filing's primary document, unless
    ``document`` is given.
    """
    document = document or Path(filing["document"]).stem + "_htm.xml"
    folder = filing["accession"].replace("-", "")
    return ARCHIVES_URL.format(cik=cik, folder=folder, document=document)


def check_index(body: bytes) -> None:
    if "directory" not in json.loads(body):
        raise ValueError("not a filing index")


def get_instance(cik: int, filing: dict) -> tuple[str, bytes]:
    """Return the URL and body of a filing's XBRL instance.

    If the instance is not named after the primary document, this function finds
    it in the filing's index.
    """
    url = instance_url(cik, filing)
    try:
        return url, get(url, check_instance(cik))
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
    index = json.loads(get(instance_url(cik, filing, "index.json"), check_index))
    names = [item["name"] for item in index["directory"]["item"]]
    (document,) = [name for name in names if name.endswith("_htm.xml")]
    url = instance_url(cik, filing, document)
    return url, get(url, check_instance(cik))


def main(parts: tuple[str, ...] = PARTS) -> None:
    if "filings" in parts and USER_AGENT == DEFAULT_USER_AGENT:
        sys.exit(
            "The SEC's filing archive needs a contact: set SEC_USER_AGENT, "
            'for example to "Your Name your@email".'
        )
    path = RAW / "manifest.json"
    manifest: dict = {}
    if set(parts) != set(PARTS) and path.exists():
        manifest = json.loads(path.read_text())

    if "facts" in parts:
        print("SEC EDGAR company facts")
        for name, _, cik in FIRMS:
            url = SEC_URL.format(cik=cik)
            # The facts are stored compressed, since each file is about 4 MB
            # uncompressed. Setting mtime=0 keeps the bytes the same whenever the
            # facts are the same.
            body = gzip.compress(get(url, check_facts(cik)), mtime=0)
            save(RAW / "sec" / f"CIK{cik:010d}.json.gz", body, url, manifest)
            time.sleep(0.2)  # The SEC allows at most 10 requests per second.

    if "damodaran" in parts:
        print("Damodaran industry datasets")
        for name in DAMODARAN:
            url = DAMODARAN_XLS.format(name=name)
            save(RAW / "damodaran" / f"{name}.xls", get(url, check_xls), url, manifest)
            url = DAMODARAN_HTML.format(name=name)
            save(RAW / "damodaran" / f"{name}.html", get(url, check_html), url, manifest)

    if "filings" in parts:
        print("SEC EDGAR filings, XBRL instances")
        for name, _, cik in FILING_FIRMS:
            filings = filing_list(cik)
            print(f" {name}: {len(filings)} filings")
            for filing in filings:
                time.sleep(0.2)
                url, body = get_instance(cik, filing)
                body = gzip.compress(body, mtime=0)
                folder = RAW / "sec" / "filings" / f"CIK{cik:010d}"
                save(folder / f"{filing['accession']}.xml.gz", body, url, manifest)

    path.write_text(json.dumps(dict(sorted(manifest.items())), indent=2) + "\n")
    print(f"Wrote {path}")


if __name__ == "__main__":
    unknown = set(sys.argv[1:]) - set(PARTS)
    if unknown:
        sys.exit(f"Unknown parts {sorted(unknown)}; choose from {list(PARTS)}")
    main(tuple(sys.argv[1:]) or PARTS)
