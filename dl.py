#!/usr/bin/env python3
"""txt folder se saare video/PDF line-by-line download."""
import re, subprocess, sys, time, urllib.parse
from pathlib import Path
import requests

SRC = Path("/sdcard/download/telegram/txt")
PARTS = Path.home() / "jrs_parts"
UA = "Dalvik/2.1.0 (Linux; U; Android 16; RMX5110 Build/BP2A.250605.015)"
H = {"Referer": "https://player.akamai.net.in/", "User-Agent": UA,
     "Accept-Encoding": "identity"}
TOK_RE = re.compile(r"edge-cache-token=([^&\s]+)")

s = requests.Session()
s.headers.update(H)

def safe(t):
    t = re.sub(r"[\\/:*?\"<>|]+", "_", t)
    t = re.sub(r"\s+", " ", t).strip(" ._")
    return (t or "untitled")[:110]

def parse(line):
    if "http" not in line:
        return None
    head, rest = line.split("http", 1)
    url = ("http" + rest).strip()
    title = head.rstrip(" :[]-").strip()
    return title or "untitled", url

def token_of(u):
    m = TOK_RE.search(u)
    return m.group(1) if m else None

def ext_for(u):
    p = u.split("?")[0].lower()
    if p.endswith(".m3u8"): return "video"
    if p.endswith(".pdf"):  return "pdf"
    return None

def download_pdf(url, out):
    with s.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        tmp = out.with_suffix(".part")
        with tmp.open("wb") as f:
            for c in r.iter_content(65536):
                f.write(c)
        tmp.replace(out)

def download_video(url, out, pool):
    p = url.split("?")[0]
    base, name = p.rsplit("/", 1)
    name = name[:-5] if name.endswith(".m3u8") else name
    tok = token_of(url) or pool.get(base) or pool.get("*")

    def fetch(u):
        return s.get(u, timeout=40)

    r = fetch(url)
    if r.status_code != 200 and tok:
        r = fetch(f"{p}?edge-cache-token={tok}")
    if r.status_code != 200:
        raise RuntimeError(f"playlist {r.status_code}")

    segs = [urllib.parse.urljoin(url, l.strip()) for l in r.text.splitlines()
            if l.strip() and not l.startswith("#")]
    if not segs:
        raise RuntimeError("playlist khaali")

    if tok:
        segs = [f"{base}/{u.split('?')[0].rsplit('/', 1)[-1]}?edge-cache-token={tok}"
                for u in segs]

    work = PARTS / safe(name)
    work.mkdir(parents=True, exist_ok=True)
    files, n = [], len(segs)
    for i, su in enumerate(segs):
        f = work / f"{i:05d}.ts"
        if not (f.exists() and f.stat().st_size > 1500):
            for a in range(4):
                try:
                    rr = s.get(su, timeout=90)
                    rr.raise_for_status()
                    if rr.content:
                        f.write_bytes(rr.content); break
                except Exception:
                    time.sleep(1 + a * 2)
            else:
                raise RuntimeError(f"seg {i} fail")
        files.append(f)
        if (i + 1) % 25 == 0 or i + 1 == n:
            print(f"    {i+1}/{n}", flush=True)

    joined = work / "all.ts"
    with joined.open("wb") as w:
        for f in files:
            w.write(f.read_bytes())
    tmp = out.with_suffix(".part.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(joined),
                    "-c", "copy", "-bsf:a", "aac_adtstoasc",
                    "-movflags", "+faststart", str(tmp)], check=True)
    tmp.replace(out)
    for f in files: f.unlink(missing_ok=True)
    joined.unlink(missing_ok=True)
    try: work.rmdir()
    except OSError: pass

def main():
    if not SRC.is_dir():
        sys.exit(f"folder nahi mila: {SRC}")

    items, seen = [], set()
    for txt in sorted(SRC.glob("*.txt")):
        for line in txt.read_text(errors="ignore").splitlines():
            pr = parse(line)
            if not pr: continue
            title, url = pr
            kind = ext_for(url)
            if not kind or url in seen: continue
            seen.add(url)
            items.append((txt.stem, title, url, kind))

    pool = {"*": None}
    for _, _, u, k in items:
        if k != "video": continue
        t = token_of(u)
        if not t: continue
        b = u.split("?")[0].rsplit("/", 1)[0]
        pool[b] = t
        pool["*"] = pool["*"] or t

    print(f"[*] {len(items)} item mile")
    ok = fail = skip = 0
    for n, (course, title, url, kind) in enumerate(items, 1):
        name = safe(f"{course} - {title}")
        out = SRC / f"{name}.{'mp4' if kind == 'video' else 'pdf'}"
        if out.exists() and out.stat().st_size > 5000:
            print(f"[{n}/{len(items)}] skip (hai): {out.name}"); skip += 1; continue
        print(f"[{n}/{len(items)}] {kind}: {out.name}", flush=True)
        try:
            if kind == "pdf": download_pdf(url, out)
            else: download_video(url, out, pool)
            print(f"    ✓ {out.stat().st_size/1048576:.1f} MB"); ok += 1
        except Exception as e:
            print(f"    ✗ {e}"); fail += 1
            out.unlink(missing_ok=True)

    print(f"\n[=] ok: {ok}  skip: {skip}  fail: {fail}")

if __name__ == "__main__":
    main()
