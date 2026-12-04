"""Build the static player with verified original files from public, immutable Git commits."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent
ORG = 'BrclioData'
LIMIT = 10_000_000_000
MAX_BLOB = 100 * 1024 ** 2
BUFFER = 1024 ** 2
MEDIA = re.compile(r'originals/([A-Za-z0-9_-]{11})/(audio\.(?:m4a|webm)|video\.mp4)')
REPO = re.compile(r'brclio-sss-(?:originals-)?[0-9]{3}')
OLD_BLOB = re.compile(r'public/(?:a/[A-Za-z0-9_-]{11}-(?:webm|m4a)/file\.(?:m4a|webm)|v/[A-Za-z0-9_-]{11}/file\.mp4)')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def inventory(lock):
    require(lock['version'] == 1 and lock['files'] and lock['repositories'], 'Empty or unsupported media lock')
    sources = lock['repositories']
    for name, source in sources.items():
        require(REPO.fullmatch(name) and re.fullmatch(r'[0-9a-f]{40}', source['commit'])
                and type(source['github_id']) is int and source['github_id'] > 0, f'Invalid source {name}')
        if 'pages_origin' in source:
            require('-originals-' not in name and re.fullmatch(r'https://[a-z0-9-]+\.pages\.dev', source['pages_origin']),
                    f'Invalid immutable archive fallback for {name}')
    require(len({s['github_id'] for s in sources.values()}) == len(sources), 'Duplicate source repository ID')
    pairs = defaultdict(set)
    paths = set()
    used = set()
    for f in lock['files']:
        name, path, source = f['repo'], f['path'], f['git_path']
        m = MEDIA.fullmatch(path)
        require(m and path not in paths and name in sources and 0 < f['bytes'] <= MAX_BLOB
                and re.fullmatch(r'[0-9a-f]{64}', f['sha256']) and re.fullmatch(r'[0-9a-f]{40}', f['git_blob_sha1']),
                f'Invalid media descriptor {path}')
        matcher = MEDIA if '-originals-' in name else OLD_BLOB
        require(matcher.fullmatch(source) and Path(source).suffix == Path(path).suffix,
                f'Invalid source path {name}/{source}')
        paths.add(path)
        used.add(name)
        kind = m.group(2).split('.')[0]
        require(kind not in pairs[m.group(1)], f'Duplicate {kind} for {m.group(1)}')
        pairs[m.group(1)].add(kind)
    require(used == sources.keys() and len(pairs) == lock['works']
            and all(kinds == {'audio','video'} for kinds in pairs.values())
            and sum(f['bytes'] for f in lock['files']) == lock['total_bytes'], 'Incomplete file pairs, sources or byte totals')
    return paths


def site_files(site):
    require(site.is_dir() and not site.is_symlink() and (site/'index.html').is_file(), 'Missing player site/index.html')
    result = {}
    for p in site.rglob('*'):
        rel = p.relative_to(site)
        require(not p.is_symlink() and rel.parts[0] != 'originals' and all(not s.startswith('.') for s in rel.parts),
                f'Unexpected player asset: {rel}')
        if p.is_file():
            result[rel.as_posix()] = p
    return result


def hash_data(stream, f, output=None):
    size = f['bytes']
    git = hashlib.sha1(f'blob {size}\0'.encode())
    sha256 = hashlib.sha256()
    remaining = size
    while remaining:
        block = stream.read(min(remaining, BUFFER))
        if not block:
            raise ValueError(f"Truncated source for {f['path']}")
        sha256.update(block)
        git.update(block)
        if output:
            output.write(block)
        remaining -= len(block)
    require(not stream.read(1), f"Source exceeds expected size for {f['path']}")
    require(git.hexdigest() == f['git_blob_sha1'] and sha256.hexdigest() == f['sha256'],
            f"SHA-256 or Git blob mismatch for {f['path']}")


def urls_for(source, f):
    repo, path = f['repo'], f['git_path']
    urls = [f"https://raw.githubusercontent.com/{ORG}/{repo}/{source['commit']}/{path}"]
    if 'pages_origin' in source:
        urls.append(source['pages_origin'] + '/' + path.removeprefix('public/'))
    return urls


def download(f, sources, root, opener=urlopen):
    dest = root / f['path']
    dest.parent.mkdir(parents=True, exist_ok=True)
    urls = urls_for(sources[f['repo']], f)
    allowed = {urlsplit(url).hostname for url in urls}
    for attempt in range(6):
        url = urls[attempt % len(urls)]
        delay = 2 ** attempt
        request = Request(url, headers={'User-Agent':'Brclio-Original-Player-Build/1.0', 'Accept-Encoding':'identity'})
        try:
            with closing(opener(request, timeout=90)) as response:
                target = urlsplit(response.geturl())
                require(target.scheme == 'https' and target.hostname in allowed and response.status == 200,
                        f"Unexpected response origin/status for {f['path']}")
                length = response.headers.get('Content-Length')
                require(length is None or length == str(f['bytes']), f"Incorrect length for {f['path']}")
                with dest.open('wb') as stream:
                    hash_data(response, f, stream)
            return f['bytes']
        except HTTPError as exc:
            with exc:
                wait = exc.headers.get('Retry-After', '')
                if wait.isdigit():
                    delay = max(delay, int(wait))
                issue = f'HTTP {exc.code}'
                if exc.code in (401, 403, 404, 410) and len(urls) == 1 and attempt >= 1:
                    break
        except (ValueError, URLError, TimeoutError, ConnectionError, http.client.HTTPException) as exc:
            issue = str(exc)
        if attempt == 5 or delay > 90:
            break
        time.sleep(delay)
    raise RuntimeError(f"Cannot verify {f['repo']}/{f['git_path']} for {f['path']}: {issue}")


def build(site, lock, output, budget, workers):
    paths = inventory(lock)
    static = site_files(site)
    total = lock['total_bytes'] + sum(p.stat().st_size for p in static.values())
    require(1 <= workers <= 16 and 0 < budget <= LIMIT, 'Invalid concurrency or output budget')
    require(total <= budget, f'Static output needs {total:,} bytes; available budget {budget:,}')
    require(not output.is_symlink() and not output.resolve().is_relative_to(site.resolve()),
            'Output cannot be a symlink or inside the player source')
    if output.exists():
        actual = {p.relative_to(output).as_posix() for p in output.rglob('*') if p.is_file()}
        require(output.is_dir() and actual == (paths | static.keys()) and not any(p.is_symlink() for p in output.rglob('*')),
                'Existing output differs from this release. Use a fresh output directory.')
        for name,p in static.items():
            require((output/name).read_bytes() == p.read_bytes(), 'Player changed. Use a fresh output directory.')
        for f in lock['files']:
            with (output/f['path']).open('rb') as src:
                hash_data(src, f)
        return total
    output.parent.mkdir(parents=True, exist_ok=True)
    require(shutil.disk_usage(output.parent).free > total, 'Insufficient build disk for the verified output')
    with tempfile.TemporaryDirectory(prefix='.originals-',dir=output.parent) as temporary:
        stage = Path(temporary)/'site'
        shutil.copytree(site, stage)
        done = 0
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(download, f, lock['repositories'], stage) for f in lock['files']]
            try:
                for n, result in enumerate(as_completed(futures), 1):
                    done += result.result()
                    if n % 50 == 0 or n == len(futures):
                        print(f'Verified {n}/{len(futures)} originals ({done:,} bytes)', flush=True)
            finally:
                for future in futures:
                    future.cancel()
        require(done == lock['total_bytes'], 'Incomplete build')
        stage.rename(output)
    return total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--site',type=Path,default=ROOT/'site')
    parser.add_argument('--lock',type=Path,default=ROOT/'media-lock.json')
    parser.add_argument('--output',type=Path,default=ROOT/'dist')
    parser.add_argument('--workers',type=int,default=os.getenv('ORIGINALS_BUILD_WORKERS','8'))
    parser.add_argument('--budget',type=int,default=os.getenv('ORIGINALS_OUTPUT_BUDGET_BYTES',str(LIMIT)))
    args=parser.parse_args()
    lock=json.loads(args.lock.read_bytes())
    size=build(args.site,lock,args.output,args.budget,args.workers)
    print(f"Built and verified {lock['works']} works and {size:,} static bytes.",flush=True)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, RuntimeError) as exc:
        sys.exit(f'Original media build failed: {exc}')
