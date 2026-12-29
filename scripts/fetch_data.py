#!/usr/bin/env python3
"""Fetch live GitHub profile telemetry into data/profile.json.

Usage:
    GH_TOKEN=... python scripts/fetch_data.py          # GitHub Actions / live API
    python scripts/fetch_data.py --print-query         # Print exact GraphQL query
    gh api graphql ... | python scripts/fetch_data.py --stdin   # Safe local run
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import urllib.request
from pathlib import Path

USER = os.environ.get("PROFILE_USER", "riokishanea")
OUT_PATH = Path(__file__).resolve().parent.parent / "data" / "profile.json"

QUERY = """query($login: String!) {
  user(login: $login) {
    login
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
          }
        }
      }
    }
    repositories(
      first: 100
      ownerAffiliations: OWNER
      isFork: false
      privacy: PUBLIC
      orderBy: {field: PUSHED_AT, direction: DESC}
    ) {
      totalCount
      nodes {
        name
        isArchived
        stargazerCount
        forkCount
        languages(first: 8, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node {
              name
              color
            }
          }
        }
      }
    }
  }
}"""

FALLBACK_COLORS = {
    "TypeScript": "#3178c6",
    "JavaScript": "#f1e05a",
    "Python": "#3572A5",
    "HTML": "#e34c26",
    "CSS": "#663399",
    "Java": "#b07219",
    "Shell": "#89e051",
    "Other": "#8b949e",
}


def fetch_remote(login: str, token: str) -> dict:
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": login}}).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": f"{login}-profile-updater",
        },
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def aggregate_languages(nodes: list[dict], login: str) -> tuple[int, list[dict]]:
    totals: dict[str, int] = {}
    colors: dict[str, str] = {}
    public_count = 0

    for node in nodes or []:
        if not node or node.get("isArchived"):
            continue
        name = (node.get("name") or "").strip()
        if name.lower() == login.lower():
            # Exclude the profile README config repo so renderer scripts don't skew stats.
            continue
        public_count += 1
        for edge in (node.get("languages") or {}).get("edges") or []:
            size = int(edge.get("size") or 0)
            lang = edge.get("node") or {}
            lname = (lang.get("name") or "").strip()
            if not lname or size <= 0:
                continue
            totals[lname] = totals.get(lname, 0) + size
            if lname not in colors:
                colors[lname] = lang.get("color") or FALLBACK_COLORS.get(lname, FALLBACK_COLORS["Other"])

    grand_total = sum(totals.values())
    if grand_total <= 0:
        return public_count, []

    ranked = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)
    top = ranked[:6]
    rest_bytes = sum(v for _, v in ranked[6:])

    languages: list[dict] = []
    for lname, size in top:
        pct = round((size / grand_total) * 100.0, 1)
        if pct <= 0:
            continue
        languages.append({
            "name": lname,
            "color": colors[lname],
            "bytes": size,
            "pct": pct,
        })

    if rest_bytes > 0:
        rest_pct = round((rest_bytes / grand_total) * 100.0, 1)
        if rest_pct >= 1.0:
            languages.append({
                "name": "Other",
                "color": FALLBACK_COLORS["Other"],
                "bytes": rest_bytes,
                "pct": rest_pct,
            })

    return public_count, languages


def build_profile(payload: dict, login: str) -> dict:
    if payload.get("errors") or not (payload.get("data") or {}).get("user"):
        sys.exit(f"GraphQL error: {payload.get('errors') or 'user not found'}")

    user = payload["data"]["user"]
    cal = user["contributionsCollection"]["contributionCalendar"]
    repo_nodes = (user.get("repositories") or {}).get("nodes") or []
    public_repo_count, languages = aggregate_languages(repo_nodes, user.get("login") or login)

    total_stars = sum(
        int(n.get("stargazerCount") or 0)
        for n in repo_nodes
        if n and not n.get("isArchived") and (n.get("name") or "").lower() != login.lower()
    )

    return {
        "login": user["login"],
        "generatedAt": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "total": int(cal["totalContributions"]),
        "publicRepoCount": public_repo_count,
        "totalStars": total_stars,
        "weeks": cal["weeks"],
        "languages": languages,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Refresh data/profile.json from GitHub GraphQL API.")
    parser.add_argument("--stdin", action="store_true", help="Read GraphQL JSON response from stdin.")
    parser.add_argument("--print-query", action="store_true", help="Print the GraphQL query and exit.")
    parser.add_argument("--user", default=USER, help="GitHub login (default: PROFILE_USER or riokishanea).")
    args = parser.parse_args()

    if args.print_query:
        print(QUERY)
        return

    if args.stdin:
        raw = sys.stdin.read().lstrip("\ufeff").strip()
        if not raw:
            sys.exit("No JSON received on stdin.")
        payload = json.loads(raw)
    else:
        token = os.environ.get("GH_TOKEN")
        if not token:
            sys.exit("GH_TOKEN is required (or pass --stdin with GraphQL JSON).")
        payload = fetch_remote(args.user, token)

    profile = build_profile(payload, args.user)
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(profile, indent=2) + "\n", encoding="utf-8")
    langs_summary = ", ".join(f"{l['name']} {l['pct']}%" for l in profile["languages"][:5])
    print(
        f"wrote {OUT_PATH} "
        f"({profile['total']} contributions, {profile['publicRepoCount']} public repos; {langs_summary})"
    )


if __name__ == "__main__":
    main()
