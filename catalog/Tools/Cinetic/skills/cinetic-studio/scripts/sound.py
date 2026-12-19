"""Find a musical direction, index local audio and print cue grids or credits."""

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit


def page_id(addr):
    """Compare public source pages. Keep identifying query fields such as the ISRC."""
    parsed = urlsplit(addr)
    if not parsed.hostname or parsed.scheme not in ("http", "https"):
        return None
    host = parsed.hostname.lower().removeprefix("www.")
    path = parsed.path.rstrip("/")
    if host == "commons.wikimedia.org" and path.startswith("/wiki/"):
        # The same item is commonly linked with or without encoded colons,
        # parentheses, accented letters and underscores.
        path = unquote(path).replace(" ", "_")
    if host == "freemusicarchive.org" and path.startswith("/index.php/"):
        path = path[10:]
    params = tuple(sorted(
        (k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if not k.lower().startswith("utm_")
    ))
    return host, path, params


def credited_pages(paths):
    """Read page links in explicit local UTF-8 credit sheets without following them."""
    pages = set()
    for path in paths:
        if not path.is_file():
            raise ValueError(f"Pass a local credit sheet to --used ({path.name}).")
        found = set()
        with path.open(encoding="utf-8-sig") as notes:
            for line in notes:
                for value in re.findall(r"""https?://[^\s<>"'`]+""", line.replace("&amp;", "&")):
                    try:
                        page = page_id(value.rstrip(".,;:)]}”’"))
                    except ValueError:
                        continue
                    if page:
                        found.add(page)
        if not found:
            raise ValueError(f"No source URLs in {path.name}. Use --avoid for titles and artists.")
        pages.update(found)
    return pages


def shortlist(candidates, limit, prefer=()):
    """Keep the first editorial match, then favor new artists and different instrumentation."""
    if limit is None:
        return candidates
    if limit < 1:
        raise ValueError("The shortlist needs at least one choice.")
    chosen = []
    pool = list(candidates)
    while pool and len(chosen) < limit:

        def distance(c):
            tags = set(c[1]["tags"].lower().split())
            score = 0.0
            for prior in chosen:
                used = set(prior[1]["tags"].lower().split())
                score += (prior[3] == c[3]) + len(tags & used) / max(1, len(tags | used))
            fit = len(tags.intersection(prefer)) / max(1, len(prefer))
            return score / max(1, len(chosen)) - fit

        pick = min(pool, key=distance)
        chosen.append(pick)
        pool.remove(pick)
    return chosen


def suggest(args):
    """Look up editorial ideas in the bundled list. No audio or network access."""
    catalog = Path(__file__).resolve().parents[1] / "references" / "catalog.json"
    data = json.loads(catalog.read_text(encoding="utf-8-sig"))
    results = []
    avoid = {word.strip().casefold() for word in args.avoid}
    used = credited_pages(args.used)
    prefer = set(args.prefer.casefold().split())
    excluded = 0
    for title, item in data[args.group].items():
        if args.key and args.key.casefold() != title.casefold():
            continue
        rights = data["rights"][item["rights"]]
        artist = item.get("artist") or rights["artist"]
        if title.casefold() in avoid or artist.casefold() in avoid:
            continue
        if used and any(page_id(item[k]) in used for k in ("source", "alternate") if k in item):
            excluded += 1
            continue
        details = [title, artist, rights["license"], item["tags"]]
        if "bpm" in item:
            details.append(f"{item['bpm']} BPM (listed)")
        if "count" in item:
            details.append(f"{item['count']} recordings")
        haystack = " ".join(details + [item["idea"]]).casefold()
        if not all(word in haystack for word in args.match.casefold().split()):
            continue
        results.append((title, item, rights, artist, details))
    if prefer:
        results.sort(key=lambda c: -len(prefer.intersection(c[1]["tags"].casefold().split())))
    picks = shortlist(results, args.shortlist, prefer)
    if not picks:
        raise ValueError(f"No {args.group} suggestion. Try fewer search words or exclusions.")
    print(data["description"])
    if used:
        print(f"Skipped {excluded} previously credited {args.group} source(s) by page link.")
    for title, item, rights, artist, details in picks:
        print()
        print(" | ".join(details))
        print(item["idea"])
        print(item["source"])
        if "alternate" in item:
            print(item["alternate"])
        credit = item.get("credit", rights.get("credit"))
        if credit:
            print(credit.format(title=title))
        if "terms" in rights:
            terms = item.get("terms", rights["terms"])
            if terms != item["source"]:
                print(terms)
            print(rights["link"])


def metadata(path):
    if not path.is_file():
        raise FileNotFoundError(path)
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file,pipe",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=codec_name,sample_rate,channels:format=duration",
            "-of",
            "json",
            str(path.resolve()),
        ],
        check=True,
        text=True,
        capture_output=True,
    )
    data = json.loads(probe.stdout)
    if not data.get("streams"):
        raise ValueError(f"No audio track in {path.name}")
    seconds = float(data["format"].get("duration", 0))
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError(f"Unknown running time in {path.name}")
    return {"audio": data["streams"][0], "duration": seconds, "sha256": digest(path)}


def digest(path):
    key = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            key.update(chunk)
    return key.hexdigest()


def read(path):
    if not path.is_file():
        return {"schema": 1, "music": {}, "fx": {}}
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if (
        not isinstance(data, dict)
        or data.get("schema") != 1
        or not all(isinstance(data.get(key), dict) for key in ("music", "fx"))
    ):
        raise ValueError(f"Use a dedicated library file. Unexpected format in {path}")
    return data


def register(args, book, path):
    if not args.file or not all(v and v.strip() for v in (args.credit, args.terms, args.key)):
        raise ValueError(
            "Supply a key, --file, --credit and --terms for a cleared local recording."
        )
    if args.key in book[args.group]:
        raise ValueError("That key is already booked. Give the new take a different name.")
    if args.source:
        u = urlsplit(args.source)
        if (
            u.scheme != "https"
            or not u.hostname
            or u.username is not None
            or any(c.isspace() for c in args.source)
        ):
            raise ValueError("Use a public HTTPS source page without credentials.")
    f = args.file.resolve(strict=True)
    info = metadata(f)
    try:
        local = Path(os.path.relpath(f, path.parent)).as_posix()
    except ValueError:
        local = str(f)
    info.update(file=local, credit=args.credit, terms=args.terms, tags=args.tags)
    if args.source:
        info["source"] = args.source
    if args.group == "music":
        if args.hit is not None:
            raise ValueError("Use --zero for a musical beat in seconds.")
        if args.bpm is not None and (not math.isfinite(args.bpm) or args.bpm <= 0):
            raise ValueError("Positive tempo required.")
        if args.zero is not None and not 0 <= args.zero < info["duration"]:
            raise ValueError("Beat must fall inside the source.")
        info.update(bpm=args.bpm, zero_s=args.zero)
    else:
        if args.zero is not None or args.bpm is not None:
            raise ValueError("Use --hit for an effect attack in milliseconds.")
        if args.hit is not None and not 0 <= args.hit < info["duration"] * 1000:
            raise ValueError("Effect attack must fall inside the recording.")
        info["hit_ms"] = args.hit
    book[args.group][args.key] = info
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf8", delete=False) as t:
        t.write(json.dumps(book, indent=2, ensure_ascii=False) + "\n")
    Path(t.name).replace(path)
    print("Recorded", args.key, info["sha256"], file=sys.stdout)


def grid(args, info):
    if args.start >= info["duration"]:
        raise ValueError("Source in-point past end of recording.")
    if args.group == "fx":
        if args.frame is None or info["hit_ms"] is None:
            raise ValueError("Choose a destination --frame and a take with a known --hit.")
        ahead = info["hit_ms"] / 1000 - args.start
        if ahead < 0:
            raise ValueError("The chosen source in-point removes the attack.")
        t = args.frame / args.fps - ahead
        print(f"Place at {max(t, 0):.6f}s. Source begins at {args.start + max(0, -t):.6f}s.")
        return
    if not info["bpm"] or info["zero_s"] is None:
        raise ValueError("Enter a measured --bpm and --zero for a steady music grid.")
    spacing = 60 / info["bpm"]
    t0 = info["zero_s"] - args.start
    end = min(args.seconds, info["duration"] - args.start)
    for i in range(math.ceil(-t0 / spacing - 1e-10), math.ceil((end - t0) / spacing)):
        t = t0 + i * spacing
        if round(t * args.fps) < round(end * args.fps):
            print(f"beat {i:03d}  {max(0, t):7.3f}s  frame {round(t * args.fps)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["suggest", "add", "list", "grid", "verify", "credits"])
    parser.add_argument("group", choices=["music", "fx"])
    parser.add_argument("key", nargs="?")
    parser.add_argument("--library", type=Path, default=Path("audio/library.json"))
    parser.add_argument("--file", type=Path)
    parser.add_argument("--credit")
    parser.add_argument("--terms")
    parser.add_argument("--source", help="Public source page to include on the receipt")
    parser.add_argument("--edits", help="Describe changes to the chosen take in the credits")
    parser.add_argument("--tags", default="")
    parser.add_argument("--match", default="")
    parser.add_argument(
        "--avoid", action="append", default=[], help="Skip a title or artist. Repeat for more."
    )
    parser.add_argument("--shortlist", type=int, help="Suggest up to N contrasting recordings")
    parser.add_argument(
        "--used", type=Path, action="append", default=[],
        help="Exclude source pages in a local UTF-8 credit sheet. Repeat for more films.",
    )
    parser.add_argument(
        "--prefer", default="",
        help="Rank by matching musical or material tags before shortlisting. Separate tags with spaces.",
    )
    parser.add_argument("--bpm", type=float)
    parser.add_argument("--zero", type=float, help="Confirmed beat in source seconds")
    parser.add_argument("--hit", type=float, help="Effect attack in source milliseconds")
    parser.add_argument("--fps", type=float, default=60.0)
    parser.add_argument("--seconds", type=float, default=40.0)
    parser.add_argument("--start", type=float, default=0, help="Source in-point in seconds")
    parser.add_argument("--frame", type=int)
    args = parser.parse_args()
    if (
        not all(map(math.isfinite, (args.fps, args.seconds, args.start)))
        or min(args.fps, args.seconds) <= 0
        or args.start < 0
    ):
        parser.error("Use positive fps and duration with a nonnegative trim.")
    if args.frame is not None and args.frame < 0:
        parser.error("Use a nonnegative destination frame.")
    if args.action == "suggest":
        return suggest(args)
    if args.avoid or args.shortlist is not None or args.prefer or args.used:
        parser.error("--avoid, --used, --prefer and --shortlist apply to suggest only.")
    location = args.library.resolve()
    book = read(location)
    if args.action == "add":
        return register(args, book, location)
    if args.action == "grid" and not args.key:
        parser.error("Pick a take by key.")
    count = 0
    credits = []
    for key, item in book[args.group].items():
        if args.key and key != args.key:
            continue
        if args.match.lower() not in (key + " " + item["credit"] + " " + item["tags"]).lower():
            continue
        count += 1
        if args.action == "list":
            if args.group == "music":
                timing = f"{item['bpm']} BPM" if item["bpm"] else "free timing"
                if item["zero_s"] is not None:
                    timing += f" · beat at {item['zero_s']} s"
            else:
                timing = f"{item['hit_ms']} ms" if item["hit_ms"] is not None else "measure attack"
            print(key, item["credit"], timing, item["tags"], item["terms"], sep=" | ")
        elif args.action == "grid":
            grid(args, item)
        else:
            src = (location.parent / item["file"]).resolve()
            if digest(src) != item["sha256"]:
                raise ValueError(f"Source has changed for {key}.")
            if args.action == "verify":
                print("Verified", key, item["sha256"])
            else:
                lines = [item["credit"], item.get("source"), item["terms"], args.edits]
                credits.append("\n".join(line.strip() for line in lines if line and line.strip()))
    if credits:
        print("\n\n".join(dict.fromkeys(credits)))
    if not count:
        parser.error(
            f"No matching {args.group} in {location}. Add cleared local recordings with 'add'."
        )


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as err:
        sys.exit(getattr(err, "stderr", None) or str(err))
