"""The ``seo-workbench`` command: pulls (gsc, inspect, crawl, psi) and reports (wins, audit,
weekly, update, sum). Reports read one snapshot folder and write JSON plus Markdown next to it."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from . import crawler, gsc, psi
from .analysis.audit import compute_audit, render_audit_markdown
from .analysis.topic import render_topic_text, topic_totals
from .analysis.updates import compute_update, load_registry, render_update_markdown
from .analysis.weekly import compute_weekly, render_weekly_markdown
from .analysis.wins import compute_wins, render_wins_markdown
from .config import DEFAULT_THRESHOLDS, Site, find_site, load_sites
from .errors import WorkbenchError
from .google_auth import access_token
from .storage import (
    previous_snapshot_dir,
    read_csv,
    read_json,
    read_jsonl,
    require,
    snapshot_dir,
    write_json,
)

log = logging.getLogger("seo_workbench")
WINS_PREVIEW_LINES = 16
DESCRIPTION = (
    "Read-only SEO workbench. Pulls: gsc, inspect, crawl, psi. Reports: wins, audit, weekly, "
    "update, sum. Reports read one snapshot folder and write JSON plus Markdown next to it."
)


def _site(args) -> Site:
    return find_site(load_sites(args.sites), args.site)


def _snapshot(args, site: Site, need: str | None) -> Path:
    return snapshot_dir(args.data_dir, site.key, args.date, need=need)


def _write_report(folder: Path, stem: str, data: dict, markdown: str) -> None:
    write_json(folder / f"{stem}.json", data)
    (folder / f"{stem}.md").write_text(markdown, encoding="utf-8", newline="\n")


def cmd_gsc_sites(args) -> None:
    for entry in gsc.GscClient(access_token()).list_sites():
        print(entry["siteUrl"], entry["permissionLevel"])


def cmd_gsc(args) -> None:
    site = _site(args)
    client = gsc.GscClient(access_token())
    out = snapshot_dir(args.data_dir, site.key, create=True)
    meta = gsc.take_snapshot(client, site, out, days=args.days)
    rows = " ".join(f"{k}={v}" for k, v in meta.items() if k.startswith("rows_"))
    print(
        f"{out}  totals={meta['current_totals']}  query_coverage={meta['query_coverage']}  {rows}"
    )


def cmd_inspect(args) -> None:
    site = _site(args)
    urls = args.urls
    if args.dropped:
        folder = snapshot_dir(args.data_dir, site.key, need="gsc_page.csv")
        urls = gsc.dropped_pages(read_csv(folder / "gsc_page.csv"))
    if not urls:
        raise WorkbenchError("no URLs to inspect")
    client = gsc.GscClient(access_token())
    out = snapshot_dir(args.data_dir, site.key, create=True) / "gsc_inspect.json"
    for result in gsc.inspect_urls(client, site, urls, out):
        print(result)


def cmd_crawl(args) -> None:
    site = _site(args)
    out = snapshot_dir(args.data_dir, site.key, create=True)
    summary = crawler.crawl(
        site.home_url,
        out,
        user_agent=args.user_agent,
        max_urls=args.max,
        rps=args.rps,
        obey_robots=not args.ignore_robots,
    )
    print(
        f"{out}  sitemap={summary.sitemap_urls} crawled={summary.crawled} "
        f"robots_blocked={summary.robots_blocked} capped={summary.capped} "
        f"seconds={summary.seconds}"
    )


def cmd_psi(args) -> None:
    site = _site(args)
    urls = args.urls
    folder = snapshot_dir(args.data_dir, site.key, need=None if urls else "gsc_page.csv")
    if not urls:
        urls = psi.default_urls(site.home_url, read_csv(folder / "gsc_page.csv"))
    results = psi.collect(urls)
    for result in results:
        print(result)
    write_json(folder / "psi.json", results)


def cmd_wins(args) -> None:
    site = _site(args)
    folder = _snapshot(args, site, "gsc_query.csv")
    inspect_file = folder / "gsc_inspect.json"
    inspections = {i["url"]: i for i in read_json(inspect_file)} if inspect_file.exists() else {}
    result = compute_wins(
        site_key=site.key,
        brand_terms=site.brand_terms,
        snapshot_name=folder.name,
        queries=read_csv(folder / "gsc_query.csv"),
        pages=read_csv(require(folder / "gsc_page.csv", "run: seo-workbench gsc <site>")),
        query_pages=read_csv(
            require(folder / "gsc_query_page.csv", "run: seo-workbench gsc <site>")
        ),
        meta=read_json(require(folder / "gsc_meta.json", "run: seo-workbench gsc <site>")),
        inspections=inspections,
    )
    markdown = render_wins_markdown(result)
    _write_report(folder, "wins", result, markdown)
    print("\n".join(markdown.splitlines()[:WINS_PREVIEW_LINES]))


def cmd_audit(args) -> None:
    site = _site(args)
    folder = _snapshot(args, site, "crawl.jsonl")
    gsc_file, psi_file = folder / "gsc_page.csv", folder / "psi.json"
    result = compute_audit(
        site_key=site.key,
        home_url=site.home_url,
        snapshot_name=folder.name,
        records=read_jsonl(folder / "crawl.jsonl"),
        sitemap=set(
            require(folder / "sitemap.txt", "re-run the crawl").read_text(encoding="utf-8").split()
        ),
        robots_txt=require(folder / "robots.txt", "re-run the crawl").read_text(encoding="utf-8"),
        gsc_pages={r["page"]: r for r in read_csv(gsc_file)} if gsc_file.exists() else None,
        psi=read_json(psi_file) if psi_file.exists() else None,
    )
    markdown = render_audit_markdown(result, DEFAULT_THRESHOLDS.near_dup)
    _write_report(folder, "audit", result.report, markdown)
    print(markdown)


def cmd_weekly(args) -> None:
    site = _site(args)
    folder = _snapshot(args, site, "gsc_d7_meta.json")
    previous = previous_snapshot_dir(folder)
    wins_pair = (
        previous is not None
        and (previous / "wins.json").exists()
        and (folder / "wins.json").exists()
    )
    weekly = compute_weekly(
        meta=read_json(folder / "gsc_d7_meta.json"),
        page_rows=read_csv(folder / "gsc_d7_page.csv"),
        query_rows=read_csv(folder / "gsc_d7_query.csv"),
        brand_terms=site.brand_terms,
        previous_wins=read_json(previous / "wins.json") if wins_pair else None,
        current_wins=read_json(folder / "wins.json") if wins_pair else None,
        previous_snapshot=previous.name if wins_pair else None,
    )
    markdown = render_weekly_markdown(site.key, weekly)
    _write_report(folder, "weekly", weekly, markdown)
    print(markdown)


def cmd_update(args) -> None:
    site = _site(args)
    folder = _snapshot(args, site, "gsc_daily_page.csv")
    country_file = folder / "gsc_daily_country.csv"
    result = compute_update(
        name=args.name,
        registry=load_registry(args.registry),
        site_key=site.key,
        domain=site.domain,
        snapshot_name=folder.name,
        daily_pages=read_csv(folder / "gsc_daily_page.csv"),
        daily_site=read_csv(require(folder / "gsc_daily.csv", "run: seo-workbench gsc <site>")),
        daily_countries=read_csv(country_file) if country_file.exists() else [],
    )
    markdown = render_update_markdown(result)
    _write_report(folder, f"update-{args.name}", result, markdown)
    print(markdown)


def cmd_sum(args) -> None:
    site = _site(args)
    folder = _snapshot(args, site, "gsc_query.csv")
    totals = topic_totals(
        args.pattern,
        read_csv(folder / "gsc_query.csv"),
        read_csv(require(folder / "gsc_query_page.csv", "run: seo-workbench gsc <site>")),
        site.brand_terms,
    )
    print(render_topic_text(totals))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="seo-workbench", description=DESCRIPTION)
    parser.add_argument(
        "--sites",
        type=Path,
        default=Path(os.environ.get("SEO_WORKBENCH_SITES", "sites.json")),
        help="site registry (default: $SEO_WORKBENCH_SITES or ./sites.json)",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(os.environ.get("SEO_WORKBENCH_DATA", "data")),
        help="snapshot root (default: $SEO_WORKBENCH_DATA or ./data)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def command(name: str, handler, help_text: str, site: bool = True, date: bool = False):
        p = sub.add_parser(name, help=help_text, description=help_text)
        if site:
            p.add_argument("site", help="registry key or domain")
        if date:
            p.add_argument("--date", help="snapshot folder YYYY-MM-DD (default: newest usable)")
        p.set_defaults(handler=handler)
        return p

    command(
        "gsc-sites", cmd_gsc_sites, "list GSC properties the service account can read", site=False
    )
    p = command("gsc", cmd_gsc, "pull a GSC snapshot: current window vs the one before")
    p.add_argument("--days", type=int, default=gsc.DEFAULT_DAYS)
    p = command("inspect", cmd_inspect, "URL Inspection plus a live status check")
    p.add_argument("urls", nargs="*")
    p.add_argument(
        "--dropped", action="store_true", help="inspect pages that fell to ~0 impressions"
    )
    p = command("crawl", cmd_crawl, "crawl the site from its sitemap (raw HTML)")
    p.add_argument("--max", type=int, default=crawler.MAX_URLS, help=f"at most {crawler.MAX_URLS}")
    p.add_argument(
        "--rps", type=float, default=crawler.DEFAULT_RPS, help=f"at most {crawler.MAX_RPS}"
    )
    p.add_argument("--user-agent", default=crawler.DEFAULT_USER_AGENT)
    p.add_argument(
        "--ignore-robots",
        action="store_true",
        help="fetch URLs robots.txt disallows; only for a site you own",
    )
    p = command("psi", cmd_psi, "PageSpeed Insights for the home page and top pages")
    p.add_argument("urls", nargs="*")
    command("wins", cmd_wins, "quick wins from the 90-day GSC snapshot", date=True)
    command("audit", cmd_audit, "technical audit of the crawl", date=True)
    command("weekly", cmd_weekly, "7 days vs the 7 before, and wins new/gone", date=True)
    p = command("update", cmd_update, "before/after a Google update", date=True)
    p.add_argument("name", help="update name from google_updates.json")
    p.add_argument("--registry", type=Path, help="another google_updates.json")
    p = command("sum", cmd_sum, "totals of non-brand queries matching a regex", date=True)
    p.add_argument("pattern")
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    args = build_parser().parse_args(argv)
    try:
        args.handler(args)
    except WorkbenchError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
