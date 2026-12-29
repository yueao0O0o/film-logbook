"""Keep the two official installers on the latest stable GitHub release."""
import argparse
import hashlib
import json
import os
import re
import subprocess
from urllib.request import HTTPRedirectHandler, Request, build_opener


INSTALLERS = ("Film-Logbook-macOS-arm64.dmg", "Film-Logbook-Windows-x64.exe")


def version(tag):
    match = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", tag)
    return tuple(map(int, match.groups())) if match else None


def api(repo, path, *, pages=False, delete=False):
    args = ["gh", "api", f"repos/{repo}/{path}"]
    if pages:
        args += ["--paginate", "--slurp"]
    if delete:
        args += ["--method", "DELETE"]
    output = subprocess.check_output(args)
    if not delete:
        result = json.loads(output)
        return [item for page in result for item in page] if pages else result


def latest_installers(repo, tag):
    release = api(repo, "releases/latest")
    if (release["tag_name"] != tag or release["draft"] or release["prerelease"]
            or not release["published_at"] or version(tag) is None):
        raise RuntimeError(f"{tag} is not the latest published stable release")
    assets = {a["name"]: a for a in release["assets"] if a["name"] in INSTALLERS}
    for name in INSTALLERS:
        asset = assets.get(name)
        if (not asset or asset["state"] != "uploaded" or asset["size"] <= 0
                or not re.fullmatch(r"sha256:[0-9a-f]{64}", asset.get("digest") or "")):
            raise RuntimeError(f"{tag} has no complete, checksummed {name}")
    return release["id"], assets


def check_download(repo, tag, asset, full):
    name = asset["name"]
    base = f"https://github.com/{repo}/releases"
    tagged = f"{base}/download/{tag}/{name}"

    class CheckVersion(HTTPRedirectHandler):
        matched = False

        def redirect_request(self, req, fp, code, msg, headers, newurl):
            self.matched |= newurl == tagged
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    redirects = CheckVersion()
    request = Request(f"{base}/latest/download/{name}", headers={} if full else {"Range": "bytes=0-0"})
    with build_opener(redirects).open(request, timeout=60) as stream:
        if not redirects.matched:
            raise RuntimeError(f"The public {name} link did not point to {tag}")
        if full:
            digest = hashlib.sha256()
            length = 0
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                length += len(chunk)
                digest.update(chunk)
            valid = length == asset["size"] and "sha256:" + digest.hexdigest() == asset["digest"]
        else:
            size = asset["size"]
            valid = (stream.headers.get("Content-Range") == f"bytes 0-0/{size}" if stream.status == 206
                     else stream.status == 200 and stream.headers.get("Content-Length") == str(size))
            valid = valid and len(stream.read(1)) == 1
        if not valid:
            raise RuntimeError(f"The public {name} download did not match the {tag} asset")


def retain(repo, tag, apply=False):
    latest_id, installers = latest_installers(repo, tag)
    for asset in installers.values():
        check_download(repo, tag, asset, full=apply)
    candidates = []
    for release in api(repo, "releases?per_page=100", pages=True):
        old_tag = release["tag_name"]
        old_version = version(old_tag)
        if (release["id"] == latest_id or release["draft"] or release["prerelease"] or not release["published_at"]
                or old_version is None or old_version >= version(tag)):
            continue
        for asset in api(repo, f"releases/{release['id']}/assets?per_page=100", pages=True):
            if asset["name"] in INSTALLERS:
                candidates.append((old_tag, asset["name"], asset["id"]))
    for old_tag, name, asset_id in candidates:
        if apply:
            # Download counts and timestamps change on a GET. Compare only the verified files.
            current_id, current = latest_installers(repo, tag)
            if current_id != latest_id or any(current[n][k] != installers[n][k]
                                               for n in INSTALLERS for k in ("id", "size", "digest")):
                raise RuntimeError("The latest release or its installers changed; stopping cleanup")
            api(repo, f"releases/assets/{asset_id}", delete=True)
        print(f"{'Removed' if apply else 'Would remove'}: {old_tag} / {name}")
    print(f"{tag}: keeping both installers; {len(candidates)} older installer(s) {'removed' if apply else 'eligible'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag", help="Expected latest stable release, e.g. v1.2.3")
    parser.add_argument("--repo", default=os.environ.get("GH_REPO", "yueao0O0o/film-logbook"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="Verify both complete downloads, then remove older installers")
    mode.add_argument("--dry-run", action="store_true", help="Check public links and list candidates (default)")
    args = parser.parse_args()
    retain(args.repo, args.tag, args.apply)
