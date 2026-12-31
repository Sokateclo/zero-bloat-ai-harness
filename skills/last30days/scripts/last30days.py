#!/usr/bin/env python3
import argparse
import json
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

UA = "DeepThinkAI-last30days/1.0"

def fetch_json(url: str, timeout: int = 12):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))

def main():
    parser = argparse.ArgumentParser(description="Recherche technique des 30 derniers jours")
    parser.add_argument("query", help="Mots-cles techniques (ex: 'flutter gradle ndk source.properties')")
    parser.add_argument("--days", type=int, default=30, help="Fenetre en jours (defaut: 30)")
    parser.add_argument("--limit", type=int, default=8, help="Nombre max de resultats par source")
    args = parser.parse_args()

    now = datetime.now(timezone.utc)
    since_dt = now - timedelta(days=args.days)
    since_date = since_dt.strftime("%Y-%m-%d")
    since_ts = int(since_dt.timestamp())

    print(f"# Resultats des {args.days} derniers jours pour : {args.query}\n")

    # 1. GitHub Issues & Discussions recentes
    gh_q = urllib.parse.quote(f"{args.query} created:>={since_date}")
    gh_url = f"https://api.github.com/search/issues?q={gh_q}&sort=updated&order=desc&per_page={args.limit}"
    print("## GitHub (Issues & PRs recents)")
    try:
        gh_data = fetch_json(gh_url)
        items = gh_data.get("items", [])
        if not items:
            print("- Aucun resultat GitHub recent.")
        for it in items:
            date_str = (it.get("updated_at") or "")[:10]
            state = it.get("state", "")
            print(f"- [{date_str}] ({state}) {it.get('title')} -> {it.get('html_url')}")
    except Exception as exc:
        print(f"- Erreur requete GitHub : {exc}")

    # 2. Hacker News (Algolia API)
    hn_q = urllib.parse.quote(args.query)
    hn_url = f"https://hn.algolia.com/api/v1/search_by_date?query={hn_q}&numericFilters=created_at_i>{since_ts}&hitsPerPage={args.limit}"
    print("\n## Hacker News (Discussions recentes)")
    try:
        hn_data = fetch_json(hn_url)
        hits = hn_data.get("hits", [])
        if not hits:
            print("- Aucune discussion HN recente.")
        for h in hits:
            title = h.get("title") or h.get("story_title") or "(commentaire)"
            date_str = (h.get("created_at") or "")[:10]
            link = h.get("url") or f"https://news.ycombinator.com/item?id={h.get('objectID')}"
            print(f"- [{date_str}] {title} -> {link}")
    except Exception as exc:
        print(f"- Erreur requete HN : {exc}")

if __name__ == "__main__":
    main()
