#!/usr/bin/env python3
"""Build the folder tree for the demo archive repo and (optionally) upload demos as release assets."""
import os, re, subprocess, sys, json, collections

DEMOS = "/home/djhebei/djhebei-matchzy-auto-tournament/docker/data-fork/demos"
REPO_DIR = "/home/djhebei/djugtv-cs2-demos"
REPO = "Z1yuguo/djugtv-cs2-demos"

EVENTS = [
    ("gala-draftlan-cs2-s2-", "gala-draft-lan-cs2-s2", "GALA Draft LAN CS2 S2"),
    ("gala-cup-cs2-s2-", "gala-cup-cs2-s2", "GALA Cup CS2 S2"),
    ("testing-cup-s2-", "testing-cup-s2", "Testing Cup S2"),
]
FN = re.compile(r"^(\d{4}-\d\d-\d\d)_(\d\d)-(\d\d)-\d\d_(\d+)_(de_[a-z0-9]+)_(.+)_vs_(.+)\.dem$")


def sh(*a, **k):
    return subprocess.run(a, check=True, text=True, capture_output=True, **k).stdout


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def stage_label(stage):
    m = re.match(r"swiss-r(\d)m(\d)$", stage)
    if m:
        return f"Swiss Round {m.group(1)}"
    if stage == "3rd-place":
        return "3rd Place Decider"
    if re.match(r"r1m\d$", stage):
        return "Semi-final"
    if stage == "r2m1":
        return "Grand Final"
    return "Test match"


def load():
    rows = sh("docker", "exec", "matchzy-postgres", "psql", "-U", "postgres", "-d", "matchzy_tournament",
              "-At", "-F", "|", "-c",
              "select match_slug,map_number,map_name,team1_score,team2_score,coalesce(demo_file_path,'') "
              "from match_map_results order by match_slug,map_number").strip().splitlines()
    series = collections.OrderedDict()
    seen = set()
    for r in rows:
        slug, n, mapname, s1, s2, path = r.split("|")
        series.setdefault(slug, []).append(dict(n=int(n) + 1, map=mapname, s1=s1, s2=s2, path=path))
        if path:
            seen.add(path)
    # demo files on disk that the panel has no row for
    for d in sorted(os.listdir(DEMOS)):
        for f in sorted(os.listdir(os.path.join(DEMOS, d))):
            rel = f"{d}/{f}"
            if f.endswith(".dem") and rel not in seen:
                m = FN.match(f)
                series.setdefault(f"unlisted-{d}-{m.group(4)}", []).append(
                    dict(n=1, map=m.group(5), s1="", s2="", path=rel))
    out = []
    for slug, maps in series.items():
        ev_dir, ev_name, stage = "test-matches", "Test matches", slug
        for pre, d, name in EVENTS:
            if slug.startswith(pre):
                ev_dir, ev_name, stage = d, name, slug[len(pre):]
        t1 = t2 = date = None
        for mp in maps:
            if mp["path"]:
                m = FN.match(os.path.basename(mp["path"]))
                mp["date"], mp["time"] = m.group(1), f"{m.group(2)}:{m.group(3)}"
                mp["file"] = os.path.basename(mp["path"])
                mp["size"] = os.path.getsize(os.path.join(DEMOS, mp["path"]))
                t1, t2 = m.group(6).replace("_", " "), m.group(7).replace("_", " ")
                date = date or mp["date"]
        w1 = sum(1 for m in maps if m["s1"] and int(m["s1"]) > int(m["s2"]))
        w2 = sum(1 for m in maps if m["s1"] and int(m["s2"]) > int(m["s1"]))
        label = stage_label(stage) if ev_dir != "test-matches" else "Test match"
        folder = f"{ev_dir}/{date}_{stage if ev_dir != 'test-matches' else slugify(slug)}_{slugify(t1)}-vs-{slugify(t2)}"
        out.append(dict(slug=slug, tag=slugify(slug), ev_dir=ev_dir, ev_name=ev_name, stage=stage, label=label,
                        t1=t1, t2=t2, date=date, w1=w1, w2=w2, maps=maps, folder=folder))
    return out


def url(s, mp):
    return f"https://github.com/{REPO}/releases/download/{s['tag']}/{mp['file']}"


def mb(n):
    return f"{n / 1e6:.0f} MB"


def build_tree(series):
    idx = ["# DJugTV CS2 demos", "",
           "Every CS2 match demo recorded by the DJugTV panel, one folder per match and one folder per map inside it.",
           "",
           "The demo files are too big for Git (GitHub refuses files over 100 MB), so each map folder holds a small "
           "`README.md` with the score and a **download link**. The files themselves are attached to this repo's "
           "[Releases](../../releases), one release per match.", ""]
    by_ev = collections.OrderedDict()
    for s in sorted(series, key=lambda s: (s["ev_dir"] == "test-matches", s["date"], s["maps"][0].get("time", ""))):
        by_ev.setdefault(s["ev_name"], []).append(s)
    for ev, ss in sorted(by_ev.items(), key=lambda kv: (kv[0] == "Test matches", kv[1][0]["date"]), reverse=False):
        idx += [f"## {ev}", "", "| Date | Time | Stage | Match | Map | Score | Demo |", "|---|---|---|---|---|---|---|"]
        for s in ss:
            mdir = os.path.join(REPO_DIR, s["folder"])
            os.makedirs(mdir, exist_ok=True)
            mr = [f"# {s['t1']} vs {s['t2']}", "", f"- **Event:** {s['ev_name']}", f"- **Stage:** {s['label']}",
                  f"- **Date:** {s['date']}", f"- **Series score:** {s['t1']} {s['w1']} – {s['w2']} {s['t2']}",
                  f"- **Panel match slug:** `{s['slug']}`", "",
                  "| Map | Started | Score | Size | Demo |", "|---|---|---|---|---|"]
            for mp in s["maps"]:
                score = f"{mp['s1']}–{mp['s2']}" if mp["s1"] else "not recorded"
                sub = f"map{mp['n']}_{mp['map']}"
                d = os.path.join(mdir, sub)
                os.makedirs(d, exist_ok=True)
                if mp["path"]:
                    link = f"[download]({url(s, mp)})"
                    body = [f"# Map {mp['n']}: {mp['map']}", "", f"**{s['t1']} {score} {s['t2']}**", "",
                            f"- **Event:** {s['ev_name']} ({s['label']})",
                            f"- **Started:** {mp['date']} {mp['time']} (Melbourne time)",
                            f"- **File:** `{mp['file']}` ({mb(mp['size'])})",
                            f"- **Download:** {url(s, mp)}", ""]
                    mr.append(f"| [{mp['n']}. {mp['map']}]({sub}/) | {mp['time']} | {score} | {mb(mp['size'])} | {link} |")
                    idx.append(f"| {mp['date']} | {mp['time']} | {s['label']} | [{s['t1']} vs {s['t2']}]({s['folder']}/) "
                               f"| {mp['map']} | {score} | {link} |")
                else:
                    body = [f"# Map {mp['n']}: {mp['map']}", "", f"**{s['t1']} {score} {s['t2']}**", "",
                            "No demo file was recorded for this map.", ""]
                    mr.append(f"| [{mp['n']}. {mp['map']}]({sub}/) | | {score} | | no demo recorded |")
                    idx.append(f"| {s['date']} | | {s['label']} | [{s['t1']} vs {s['t2']}]({s['folder']}/) "
                               f"| {mp['map']} | {score} | no demo recorded |")
                open(os.path.join(d, "README.md"), "w").write("\n".join(body))
            open(os.path.join(mdir, "README.md"), "w").write("\n".join(mr) + "\n")
        idx.append("")
    open(os.path.join(REPO_DIR, "README.md"), "w").write("\n".join(idx))


def upload(series):
    existing = {}
    for s in series:
        files = [mp for mp in s["maps"] if mp["path"]]
        if not files:
            continue
        r = subprocess.run(["gh", "release", "view", s["tag"], "-R", REPO, "--json", "assets"],
                           text=True, capture_output=True)
        if r.returncode != 0:
            title = f"{s['date']} · {s['ev_name']} · {s['label']} · {s['t1']} vs {s['t2']}"
            notes = f"{s['t1']} {s['w1']} – {s['w2']} {s['t2']}\n\nFolder: https://github.com/{REPO}/tree/main/{s['folder']}"
            sh("gh", "release", "create", s["tag"], "-R", REPO, "--title", title, "--notes", notes)
            have = {}
        else:
            have = {a["name"]: a["size"] for a in json.loads(r.stdout)["assets"]}
        for mp in files:
            if have.get(mp["file"]) == mp["size"]:
                print("have", mp["file"], flush=True)
                continue
            p = os.path.join(DEMOS, mp["path"])
            for attempt in range(4):
                r = subprocess.run(["gh", "release", "upload", s["tag"], p, "-R", REPO, "--clobber"],
                                   text=True, capture_output=True)
                if r.returncode == 0:
                    print("ok  ", mp["file"], mb(mp["size"]), flush=True)
                    break
                print("retry", mp["file"], r.stderr.strip()[:200], flush=True)
            else:
                print("FAIL", mp["file"], flush=True)
    print("DONE", flush=True)


if __name__ == "__main__":
    s = load()
    if sys.argv[1] == "tree":
        build_tree(s)
        print(len(s), "series,", sum(1 for x in s for m in x["maps"] if m["path"]), "demos,",
              f"{sum(m.get('size', 0) for x in s for m in x['maps']) / 1e9:.1f} GB")
    elif sys.argv[1] == "upload":
        upload(s)
