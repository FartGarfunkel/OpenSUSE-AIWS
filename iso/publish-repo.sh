#!/bin/bash
# Publish the signed AIWS package repository that installed systems update from
# (system/zypp/aiws.repo -> https://fartgarfunkel.github.io/OpenSUSE-AIWS/repo/tumbleweed/).
#
#   iso/publish-repo.sh            build from git HEAD, sign, index, push gh-pages
#   iso/publish-repo.sh --dry-run  everything except the push
#
# Packages: aiws + subpackages (noarch, from packaging/aiws.spec) and the prebuilt
# extras that do not depend on the KWin version (aiws-whisper-cpp, omarchy-*). The Glass blur
# effect is NOT published: each PC keeps its own copy matched to its KWin
# (aiws-better-blur), and a repo copy would fight that on every `zypper dup`.
#
# Release number = commits in HEAD, so every publish is an update for zypper.
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
W=${AIWS_BUILD:-$HOME/.cache/aiws-build}
PAGES=$W/pages
OUT=$PAGES/repo/tumbleweed
DRY=0; [[ ${1:-} == --dry-run ]] && DRY=1
say() { printf '\033[1;32m▸\033[0m %s\n' "$*"; }
die() { printf '\033[1;31m✗\033[0m %s\n' "$*" >&2; exit 1; }
for t in rpmbuild rpmsign createrepo_c gpg git gh; do command -v $t >/dev/null || die "missing $t"; done
[[ -z $(git -C "$REPO" status --porcelain -- src data system packaging bin) ]] || die "commit your changes first"

VERSION=$(awk '/^Version:/ {print $2; exit}' "$REPO/packaging/aiws.spec")
REL=$(git -C "$REPO" rev-list --count HEAD)
export GNUPGHOME=${AIWS_GNUPGHOME:-$HOME/.local/share/aiws-build/gnupg}
SIGN_ID=$(gpg --batch --with-colons --list-secret-keys "OpenSUSE AIWS Build <aiws-build@localhost>" | awk -F: '/^sec/ {print $5; exit}')
[[ -n $SIGN_ID ]] || die "the AIWS build key is missing ($GNUPGHOME)"
[[ $(gpg --batch --with-colons --show-keys "$REPO/data/keys/aiws-build.asc" | awk -F: '/^pub/ {print $5; exit}') == "$SIGN_ID" ]] ||
  die "data/keys/aiws-build.asc is not the build key"

say "building AIWS $VERSION-$REL from $(git -C "$REPO" rev-parse --short HEAD)"
B=$W/publish; rm -rf "$B"; mkdir -p "$B/SOURCES" "$B/SPECS"
git -C "$REPO" archive --format=tar.gz --prefix="aiws-$VERSION/" -o "$B/SOURCES/aiws-$VERSION.tar.gz" HEAD
"$REPO/packaging/omarchy-fetch.sh" "$B/SOURCES" >/dev/null || die "could not fetch Omarchy (packaging/omarchy.lock)"
cp "$REPO/packaging/aiws-rpmlintrc" "$B/SOURCES/"; cp "$REPO/packaging/aiws.spec" "$B/SPECS/"
nice -n 10 rpmbuild -bb --nodeps --define "_topdir $B" --define "omarchy_tag $(sed -n 's/^tag=//p' "$REPO/packaging/omarchy.lock")" --define "aiws_release $REL" "$B/SPECS/aiws.spec" >"$B/build.log" 2>&1 ||
  { tail -20 "$B/build.log"; die "rpmbuild failed"; }
rm -f "$B"/RPMS/noarch/agama-products-aiws-*.rpm
mkdir -p "$B/RPMS/x86_64"
for f in "$W"/extra-rpms/aiws-whisper-cpp-*.rpm; do [[ -f $f ]] && cp "$f" "$B/RPMS/x86_64/"; done
# ai-usagebar for the AI Usage Omarchy plugin: upstream's signed release, checked and packaged
"$REPO/packaging/build-ai-usagebar.sh" >/dev/null || die "could not build ai-usagebar (packaging/ai-usagebar.lock)"
cp "$W"/extra-rpms/ai-usagebar-*.x86_64.rpm "$B/RPMS/x86_64/"
# Omarchy's apps, screensaver and local-model engine (vm/build-omarchy-apps.sh): Qt's public
# API only, so any newer Tumbleweed Qt runs them; `aiws update` brings new versions
for f in "$W"/extra-rpms/omarchy-*.rpm; do
  [[ -f $f ]] || continue
  a=$(rpm -qp --qf '%{ARCH}' "$f" 2>/dev/null); mkdir -p "$B/RPMS/$a"; cp "$f" "$B/RPMS/$a/"
done

say "signing with $SIGN_ID"
rpmsign --addsign --define "_gpg_name $SIGN_ID" --define "_gpg_path $GNUPGHOME" \
  --define "__gpg_sign_cmd %{__gpg} gpg --batch --no-verbose --no-armor --pinentry-mode loopback --passphrase '' -u %{_gpg_name} -sbo %{__signature_filename} %{__plaintext_filename}" \
  "$B"/RPMS/*/*.rpm >/dev/null || die "rpmsign failed"

say "preparing the gh-pages tree"
if [[ ! -d $PAGES/.git ]]; then
  rm -rf "$PAGES"
  if git -C "$REPO" ls-remote --exit-code origin gh-pages >/dev/null 2>&1; then
    git clone -q --branch gh-pages --single-branch "$(git -C "$REPO" remote get-url origin)" "$PAGES"
  else
    mkdir -p "$PAGES"; git -C "$PAGES" init -q -b gh-pages
    git -C "$PAGES" remote add origin "$(git -C "$REPO" remote get-url origin)"
  fi
fi
git -C "$PAGES" pull -q --ff-only origin gh-pages 2>/dev/null || true
rm -rf "$OUT"; mkdir -p "$OUT"
cp -r "$B"/RPMS/* "$OUT/"
createrepo_c -q "$OUT"
gpg --batch --yes --pinentry-mode loopback --passphrase '' -u "$SIGN_ID" --detach-sign --armor \
  -o "$OUT/repodata/repomd.xml.asc" "$OUT/repodata/repomd.xml"
cp "$REPO/data/keys/aiws-build.asc" "$OUT/repodata/repomd.xml.key"
touch "$PAGES/.nojekyll"
cat >"$PAGES/index.html" <<EOF
<!doctype html><meta charset="utf-8"><title>OpenSUSE AIWS packages</title>
<h1>OpenSUSE AIWS package repository</h1>
<p>AIWS $VERSION-$REL for openSUSE Tumbleweed. Installed AIWS systems update from here automatically
(<code>zypper dup</code> or <code>aiws update</code>). Signed with key $SIGN_ID
(<a href="repo/tumbleweed/repodata/repomd.xml.key">public key</a>).</p>
<p>Source: <a href="https://github.com/FartGarfunkel/OpenSUSE-AIWS">github.com/FartGarfunkel/OpenSUSE-AIWS</a></p>
EOF
gpg --batch --verify "$OUT/repodata/repomd.xml.asc" "$OUT/repodata/repomd.xml" 2>/dev/null || die "index signature does not verify"
say "repository: $(find "$OUT" -name '*.rpm' | wc -l) packages, $(du -sh "$OUT" | cut -f1)"
find "$OUT" -name '*.rpm' -printf '  %f\n' | sort

if (( DRY )); then say "dry run: not pushed ($PAGES)"; exit 0; fi
git -C "$PAGES" add -A
git -C "$PAGES" -c user.name="OpenSUSE AIWS" -c user.email="aiws-build@localhost" commit -q -m "AIWS $VERSION-$REL" || true
git -C "$PAGES" push -q origin gh-pages
SLUG=$(git -C "$REPO" remote get-url origin | sed -E 's#^.*github.com[:/]##; s#\.git$##')
gh api "repos/$SLUG/pages" >/dev/null 2>&1 ||
  gh api -X POST "repos/$SLUG/pages" -f "source[branch]=gh-pages" -f "source[path]=/" >/dev/null
say "published: https://fartgarfunkel.github.io/OpenSUSE-AIWS/repo/tumbleweed/"
