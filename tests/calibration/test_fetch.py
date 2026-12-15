"""Unit tests of fetch.py.

The tests mock the network, so they run offline.

Run the tests from the repository root:

    python -m pytest tests -v
"""

from __future__ import annotations

import contextlib
import datetime as dt
import gzip
import hashlib
import http.client
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import fetch

OLE = bytes.fromhex("D0CF11E0A1B11AE1")


def instance(cik: int) -> bytes:
    """Return a minimal XBRL instance for a firm."""
    return (
        b'<?xml version="1.0" encoding="utf-8"?>\n<xbrli:xbrl>\n'
        b'<dei:EntityCentralIndexKey contextRef="c-1">%010d</dei:EntityCentralIndexKey>\n'
        b"</xbrli:xbrl>\n" % cik
    )


def filing_page(*filings) -> dict:
    """Return a list of filings in the layout of the submissions API, with one
    list for each column.
    """
    columns = ["accessionNumber", "form", "reportDate", "primaryDocument", "isInlineXBRL"]
    return {column: [f[i] for f in filings] for i, column in enumerate(columns)}


def submissions(cik: int) -> dict:
    """Return a firm's submissions.

    One filing in range is among the recent filings, and another is on an older
    page. A still older page is one that main must not request.
    """
    recent = filing_page(
        ("A-26-1", "10-Q", "2026-06-30", "x-20260630.htm", 1),
        ("A-26-2", "8-K", "2026-07-01", "x-20260701.htm", 1),
        ("A-26-3", "10-K/A", "2025-12-31", "x-20251231.htm", 1),
        ("A-20-1", "10-Q", "2020-12-31", "x-20201231.htm", 0),
    )
    files = [
        {"name": f"CIK{cik:010d}-submissions-001.json", "filingFrom": "2019-01-01",
         "filingTo": "2023-01-01"},
        {"name": f"CIK{cik:010d}-submissions-002.json", "filingFrom": "2010-01-01",
         "filingTo": "2018-12-31"},
    ]
    return {"cik": str(cik), "filings": {"recent": recent, "files": files}}


OLDER_PAGE = filing_page(("A-22-1", "10-K", "2021-12-31", "x-20211231.htm", 1))


class FakeResponse:
    """A stand-in for the response that urllib.request.urlopen returns."""

    def __init__(self, body: bytes, headers: dict | None = None, error=None):
        self.body = body
        self.headers = {"Content-Length": str(len(body))} if headers is None else headers
        self.error = error

    def read(self) -> bytes:
        if self.error is not None:
            raise self.error
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None


def accept(body: bytes) -> None:
    pass


def reject_error_page(body: bytes) -> None:
    if body.startswith(b"<html>"):
        raise ValueError("error page")


@mock.patch.object(fetch.time, "sleep")
class GetTest(unittest.TestCase):
    def get(self, responses, check=accept, url="https://example.org/x"):
        with (
            mock.patch.object(fetch.urllib.request, "urlopen", side_effect=responses) as urlopen,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            return fetch.get(url, check), urlopen

    def test_returns_body(self, sleep):
        body, urlopen = self.get([FakeResponse(b"data")])
        self.assertEqual(body, b"data")
        self.assertEqual(urlopen.call_count, 1)
        sleep.assert_not_called()

    def test_sends_user_agent_and_escapes_ampersand(self, sleep):
        url = fetch.DAMODARAN_XLS.format(name="R&D")
        _, urlopen = self.get([FakeResponse(b"data")], url=url)
        request = urlopen.call_args.args[0]
        self.assertEqual(
            request.full_url, "https://pages.stern.nyu.edu/~adamodar/pc/datasets/R%26D.xls"
        )
        self.assertEqual(request.get_header("User-agent"), fetch.USER_AGENT)
        self.assertEqual(request.get_header("Accept-encoding"), "gzip")

    def test_decompresses_gzip(self, sleep):
        packed = gzip.compress(b"data")
        response = FakeResponse(
            packed, {"Content-Length": str(len(packed)), "Content-Encoding": "gzip"}
        )
        body, _ = self.get([response])
        self.assertEqual(body, b"data")

    def test_accepts_missing_content_length(self, sleep):
        body, _ = self.get([FakeResponse(b"data", headers={})])
        self.assertEqual(body, b"data")

    def test_retries_short_download(self, sleep):
        short = FakeResponse(b"da", {"Content-Length": "4"})
        body, urlopen = self.get([short, FakeResponse(b"data")])
        self.assertEqual(body, b"data")
        self.assertEqual(urlopen.call_count, 2)

    def test_retries_cut_off_chunked_download(self, sleep):
        cut = FakeResponse(b"", headers={}, error=http.client.IncompleteRead(b"da"))
        body, urlopen = self.get([cut, FakeResponse(b"data")])
        self.assertEqual(body, b"data")
        self.assertEqual(urlopen.call_count, 2)

    def test_retries_network_error(self, sleep):
        body, urlopen = self.get([urllib.error.URLError("down"), FakeResponse(b"data")])
        self.assertEqual(body, b"data")
        self.assertEqual(urlopen.call_count, 2)

    def test_retries_body_that_fails_check(self, sleep):
        responses = [FakeResponse(b"<html>rate limit</html>"), FakeResponse(b"data")]
        body, urlopen = self.get(responses, check=reject_error_page)
        self.assertEqual(body, b"data")
        self.assertEqual(urlopen.call_count, 2)

    def test_retries_corrupt_gzip(self, sleep):
        corrupt = FakeResponse(b"not gzip", {"Content-Encoding": "gzip"})
        body, _ = self.get([corrupt, FakeResponse(b"data")])
        self.assertEqual(body, b"data")

    def test_gives_up_after_tries(self, sleep):
        responses = [FakeResponse(b"<html>down</html>")] * fetch.TRIES
        with self.assertRaises(ValueError):
            self.get(responses, check=reject_error_page)
        self.assertEqual(sleep.call_count, fetch.TRIES - 1)


class CheckTest(unittest.TestCase):
    def test_check_facts(self):
        check = fetch.check_facts(1045810)
        check(json.dumps({"cik": 1045810, "facts": {}}).encode())
        # A CIK stored as a string, as in CoreWeave's file.
        check(json.dumps({"cik": "0001045810"}).encode())
        with self.assertRaises(ValueError):
            check(json.dumps({"cik": 789019}).encode())  # A file for another company.
        with self.assertRaises(ValueError):
            check(b'{"cik": 1045810, "facts": {"us-ga')  # A cut-off file.
        with self.assertRaises(ValueError):
            check(b"<html>Request Rate Threshold Exceeded</html>")
        with self.assertRaises(ValueError):
            check(b"{}")

    def test_check_submissions(self):
        check = fetch.check_submissions(789019)
        check(json.dumps(submissions(789019)).encode())
        with self.assertRaises(ValueError):
            check(json.dumps(submissions(2488)).encode())  # A file for another company.
        with self.assertRaises(ValueError):
            check(json.dumps({"cik": "789019"}).encode())  # A file without filings.
        with self.assertRaises(ValueError):
            check(b"<html>Request Rate Threshold Exceeded</html>")

    def test_check_filing_page(self):
        fetch.check_filing_page(json.dumps(OLDER_PAGE).encode())
        with self.assertRaises(ValueError):
            fetch.check_filing_page(b"{}")
        with self.assertRaises(ValueError):
            fetch.check_filing_page(b'{"accessionNumber": ["0001')  # A cut-off page.

    def test_check_instance(self):
        check = fetch.check_instance(789019)
        check(instance(789019))
        check(instance(789019).replace(b"xbrli:xbrl", b"xbrl"))  # An instance without the prefix.
        with self.assertRaises(ValueError):
            check(instance(2488))  # An instance for another company.
        with self.assertRaises(ValueError):
            check(instance(789019)[:-20])  # A cut-off instance.
        with self.assertRaises(ValueError):
            check(b"<!DOCTYPE html><title>Undeclared Automated Tool</title>")
        with self.assertRaises(ValueError):
            check(instance(789019).replace(b"EntityCentralIndexKey", b"EntityRegistrantName"))

    def test_check_xls(self):
        fetch.check_xls(OLE + b"rest")
        with self.assertRaises(ValueError):
            fetch.check_xls(b"<!DOCTYPE html>")

    def test_check_html(self):
        fetch.check_html(b"<html><TABLE><tr><td>1</td></tr></TABLE></html>")
        with self.assertRaises(ValueError):
            fetch.check_html(b"<html><table><tr><td>1</td>")  # A cut-off page.


class SaveTest(unittest.TestCase):
    def test_writes_file_and_manifest_entry(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(fetch, "RAW", Path(tmp)):
            manifest: dict = {}
            path = Path(tmp) / "sec" / "x.json.gz"
            with contextlib.redirect_stdout(io.StringIO()):
                fetch.save(path, b"abc", "https://example.org/x", manifest)
            self.assertEqual(path.read_bytes(), b"abc")
        entry = manifest["sec/x.json.gz"]
        self.assertEqual(entry["url"], "https://example.org/x")
        self.assertEqual(entry["bytes"], 3)
        self.assertEqual(entry["sha256"], hashlib.sha256(b"abc").hexdigest())
        retrieved = dt.datetime.fromisoformat(entry["retrieved"])
        self.assertLess(abs(dt.datetime.now(dt.UTC) - retrieved), dt.timedelta(minutes=1))


class FilingsTest(unittest.TestCase):
    def test_selects_reports_in_range(self):
        filings = fetch.select_filings([submissions(789019)["filings"]["recent"], OLDER_PAGE])
        self.assertEqual(
            filings,
            [
                {"accession": "A-22-1", "form": "10-K", "report_date": "2021-12-31",
                 "document": "x-20211231.htm"},
                {"accession": "A-26-1", "form": "10-Q", "report_date": "2026-06-30",
                 "document": "x-20260630.htm"},
            ],
        )

    def test_keeps_a_filing_listed_twice_once(self):
        page = filing_page(("A-26-1", "10-Q", "2026-06-30", "x.htm", 1))
        self.assertEqual(len(fetch.select_filings([page, page])), 1)

    def test_rejects_filing_without_inline_xbrl(self):
        page = filing_page(("A-21-1", "10-Q", "2021-03-31", "x.htm", 0))
        with self.assertRaises(ValueError):
            fetch.select_filings([page])

    def test_instance_url(self):
        filing = {"accession": "0001193125-26-436133", "document": "msft-20260930.htm"}
        self.assertEqual(
            fetch.instance_url(789019, filing),
            "https://www.sec.gov/Archives/edgar/data/789019/000119312526436133/"
            "msft-20260930_htm.xml",
        )

    def test_finds_instance_with_another_name_in_index(self):
        filing = {"accession": "A-26-1", "document": "x-20260630.htm"}
        index = {"directory": {"item": [{"name": "x-20260630.htm"}, {"name": "y_htm.xml"}]}}
        urls = []

        def fake_get(url, check):
            urls.append(url)
            if url.endswith("x-20260630_htm.xml"):
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            body = json.dumps(index).encode() if url.endswith("index.json") else instance(1)
            check(body)
            return body

        with mock.patch.object(fetch, "get", fake_get):
            url, body = fetch.get_instance(1, filing)
        base = "https://www.sec.gov/Archives/edgar/data/1/A261/"
        self.assertEqual(url, base + "y_htm.xml")
        self.assertEqual(body, instance(1))
        self.assertEqual(urls, [base + "x-20260630_htm.xml", base + "index.json", url])

    def test_other_errors_are_not_looked_up(self):
        def fake_get(url, check):
            raise urllib.error.HTTPError(url, 403, "Forbidden", {}, None)

        with mock.patch.object(fetch, "get", fake_get), self.assertRaises(urllib.error.HTTPError):
            fetch.get_instance(1, {"accession": "A-26-1", "document": "x.htm"})

    def test_filing_list_reads_only_pages_in_range(self):
        urls = []

        def fake_get(url, check):
            urls.append(url)
            body = json.dumps(OLDER_PAGE if "submissions-" in url else submissions(789019))
            check(body.encode())
            return body.encode()

        with mock.patch.object(fetch, "get", fake_get), mock.patch.object(fetch.time, "sleep"):
            filings = fetch.filing_list(789019)
        self.assertEqual([f["accession"] for f in filings], ["A-22-1", "A-26-1"])
        self.assertEqual(
            urls,
            ["https://data.sec.gov/submissions/CIK0000789019.json",
             "https://data.sec.gov/submissions/CIK0000789019-submissions-001.json"],
        )


class MainTest(unittest.TestCase):
    """Run main() against a fake server, and check what is written to disk."""

    def fake_get(self, url: str, check) -> bytes:
        self.urls.append(url)
        if url.startswith("https://data.sec.gov/submissions/"):
            cik = int(url.split("CIK")[1][:10])
            page = OLDER_PAGE if "submissions-" in url else submissions(cik)
            body = json.dumps(page).encode()
        elif url.startswith("https://www.sec.gov/Archives/"):
            body = instance(int(url.split("/")[6]))
        elif url.startswith("https://data.sec.gov/"):
            cik = int(url.split("CIK")[1].split(".")[0])
            body = json.dumps({"cik": cik, "facts": {"us-gaap": {}}}).encode()
        elif url.endswith(".xls"):
            body = OLE + url.encode()
        else:
            body = b"<table><tr><td>" + url.encode() + b"</td></tr></table>"
        check(body)  # main must pair each file with a check that accepts the file.
        return body

    @contextlib.contextmanager
    def fake_server(self):
        self.urls: list[str] = []
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.object(fetch, "RAW", Path(tmp)),
            mock.patch.object(fetch, "get", self.fake_get),
            mock.patch.object(fetch, "USER_AGENT", "Name name@example.org"),
            mock.patch.object(fetch.time, "sleep"),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            yield Path(tmp)

    def test_main(self):
        with self.fake_server() as tmp:
            fetch.main()
            raw = Path(tmp)
            manifest = json.loads((raw / "manifest.json").read_text())
            files = sorted(str(p.relative_to(raw)) for p in raw.rglob("*") if p.is_file())

            for _, _, cik in fetch.FIRMS:
                path = raw / "sec" / f"CIK{cik:010d}.json.gz"
                facts = json.loads(gzip.decompress(path.read_bytes()))
                self.assertEqual(facts["cik"], cik)
                # The file was compressed with mtime=0.
                self.assertEqual(path.read_bytes()[4:8], b"\0\0\0\0")
            for name in fetch.DAMODARAN:
                xls = (raw / "damodaran" / f"{name}.xls").read_bytes()
                self.assertTrue(xls.startswith(OLE))
                self.assertIn(b"</table>", (raw / "damodaran" / f"{name}.html").read_bytes())
            for _, _, cik in fetch.FILING_FIRMS:
                folder = raw / "sec" / "filings" / f"CIK{cik:010d}"
                self.assertEqual(
                    sorted(p.name for p in folder.iterdir()), ["A-22-1.xml.gz", "A-26-1.xml.gz"]
                )
                body = (folder / "A-26-1.xml.gz").read_bytes()
                self.assertEqual(gzip.decompress(body), instance(cik))
                self.assertEqual(body[4:8], b"\0\0\0\0")  # The body was compressed with mtime=0.
                self.assertEqual(
                    manifest[f"sec/filings/CIK{cik:010d}/A-26-1.xml.gz"]["url"],
                    f"https://www.sec.gov/Archives/edgar/data/{cik}/A261/x-20260630_htm.xml",
                )
            for relative, entry in manifest.items():
                body = (raw / relative).read_bytes()
                self.assertEqual(entry["bytes"], len(body))
                self.assertEqual(entry["sha256"], hashlib.sha256(body).hexdigest())

        # Each filing firm has four files. These are its submissions, one older page of
        # filings, and two instances.
        filing_files = 2 * len(fetch.FILING_FIRMS)
        expected = len(fetch.FIRMS) + 2 * len(fetch.DAMODARAN) + filing_files
        self.assertEqual(len(self.urls), expected + 2 * len(fetch.FILING_FIRMS))
        self.assertEqual(sorted(manifest), [f for f in files if f != "manifest.json"])
        self.assertEqual(len(manifest), expected)

    def test_one_part_keeps_the_others_in_the_manifest(self):
        with self.fake_server() as raw:
            (raw / "manifest.json").write_text(json.dumps({"damodaran/cash.xls": {"bytes": 1}}))
            fetch.main(("filings",))
            manifest = json.loads((raw / "manifest.json").read_text())
        self.assertEqual(manifest["damodaran/cash.xls"], {"bytes": 1})
        self.assertEqual(len(manifest), 1 + 2 * len(fetch.FILING_FIRMS))
        self.assertFalse(any("companyfacts" in url for url in self.urls))

    def test_filings_need_a_contact(self):
        with (
            mock.patch.object(fetch, "USER_AGENT", fetch.DEFAULT_USER_AGENT),
            mock.patch.object(fetch, "get") as get,
            self.assertRaises(SystemExit),
        ):
            fetch.main(("filings",))
        get.assert_not_called()


class SourcesTest(unittest.TestCase):
    def test_firms(self):
        """The eight firms of the report's calibration, plus CoreWeave."""
        names = [name for name, _, _ in fetch.FIRMS]
        self.assertEqual(
            sorted(names),
            sorted(["Nvidia", "Microsoft", "Oracle", "AMD", "Broadcom", "Amazon",
                    "Alphabet", "Meta", "CoreWeave"]),
        )
        self.assertEqual(len({cik for _, _, cik in fetch.FIRMS}), len(fetch.FIRMS))

    def test_damodaran_datasets(self):
        """The five datasets that the report cites, at the URLs in
        references.bib.
        """
        self.assertEqual(sorted(fetch.DAMODARAN), sorted(["psdata", "cash", "histgr", "R&D", "wacc"]))
        bib = (
            fetch.ROOT / "products" / "technical-annex" / "references.bib"
        ).read_text()
        for name in fetch.DAMODARAN:
            self.assertIn(fetch.DAMODARAN_HTML.format(name=name), bib)

