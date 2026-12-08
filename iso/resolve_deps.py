#!/usr/bin/python3
"""Which packages must ride along on the AIWS ISO for an offline install?

  resolve_deps.py <dvd-primary.xml> <oss-primary.xml> [--also <primary.xml>=<repo-url>]... <pkg>... > list.tsv

Walks the Requires of <pkg>... through the full Tumbleweed OSS metadata and
keeps every package whose need is not already met by the DVD. Output:
name<TAB>arch<TAB>location-href (relative to the OSS repo; a full URL for packages from an
--also repository, e.g. non-oss for Steam).
Rich deps like "(a if b)" are resolved for their first alternative that
the DVD or OSS can satisfy; conditional parts are skipped, and a conditional
dependency nobody carries ("(nvidia-gl-G06-32bit if nvidia-gl-G06)", NVIDIA's own
repository) never makes a package count as uninstallable.
"""
import re
import sys
import xml.etree.ElementTree as ET

NS = {"c": "http://linux.duke.edu/metadata/common", "rpm": "http://linux.duke.edu/metadata/rpm"}
ARCH_OK = {"x86_64", "noarch"}


def load(path, base=None, pkgs=None, provides=None):
    pkgs = {} if pkgs is None else pkgs
    provides = {} if provides is None else provides
    for _, el in ET.iterparse(path, events=("end",)):
        if el.tag != "{%s}package" % NS["c"]:
            continue
        arch = el.findtext("c:arch", namespaces=NS)
        if arch not in ARCH_OK:
            el.clear()
            continue
        name = el.findtext("c:name", namespaces=NS)
        fmt = el.find("c:format", NS)
        prov = [e.get("name") for e in fmt.iterfind("rpm:provides/rpm:entry", NS)]
        prov += [f.text for f in el.iterfind("c:format/c:file", NS) if f.text]
        req = [e.get("name") for e in fmt.iterfind("rpm:requires/rpm:entry", NS)
               if e.get("pre") != "1" or True]
        loc = el.find("c:location", NS).get("href")
        if base:
            loc = base.rstrip("/") + "/" + loc
        ver = el.find("c:version", NS)
        key = (name, arch)
        evr = (ver.get("ver"), ver.get("rel"))
        if key in pkgs and pkgs[key]["evr"] >= evr:
            el.clear()
            continue
        pkgs[key] = {"name": name, "arch": arch, "req": req, "loc": loc, "evr": evr}
        for p in prov + [name]:
            provides.setdefault(p, set()).add(key)
        el.clear()
    return pkgs, provides


def alternatives(dep):
    """Split simple rich deps: (a or b) -> [a, b]; (a if b) -> [a]; (a with b) -> [a]."""
    d = dep.strip()
    if not d.startswith("("):
        return [d]
    d = d[1:-1]
    if " if " in d or " unless " in d:
        return [d.split(" if ")[0].split(" unless ")[0].strip("() ")]
    if " or " in d:
        return [x.strip("() ").split(" ")[0] for x in d.split(" or ")]
    return [re.split(r" (with|and|without) ", d)[0].strip("() ").split(" ")[0]]


def main():
    dvd_pkgs, dvd_prov = load(sys.argv[1])
    oss_pkgs, oss_prov = load(sys.argv[2])
    rest, args = sys.argv[3:], []
    while rest:
        a = rest.pop(0)
        if a == "--also":             # another repository (non-oss): same index, full URLs
            path, url = rest.pop(0).split("=", 1)
            load(path, url, oss_pkgs, oss_prov)
        else:
            args.append(a)
    dvd_names = {n for n, _ in dvd_pkgs}
    want = []
    for a in args:                    # @file = one requirement per line (rich deps allowed)
        if a.startswith("@"):
            want += [l.strip() for l in open(a[1:]) if l.strip()]
        else:
            want.append(a)
    # rich deps like "(krohnkite if kwin6)" / "(dolphin or nautilus)": take the
    # first alternative the DVD or OSS can provide
    want = [next((x for x in alternatives(w) if x in dvd_names or x in oss_prov), alternatives(w)[0])
            if w.startswith("(") else w for w in want]
    picked, queue, unresolved, broken = {}, list(want), [], {}
    benign = re.compile(r"^\(kmod\(|if python3\d*-base|this-is-only-for-build-envs")
    while queue:
        item = queue.pop()
        if item in dvd_names:
            continue
        cands = [k for k in oss_prov.get(item, ()) if k in oss_pkgs]
        if not cands:
            unresolved.append(item)
            continue
        # prefer the package literally named like the request, then x86_64
        cands.sort(key=lambda k: (k[0] != item, k[1] != "x86_64", k[0]))
        key = cands[0]
        if key in picked:
            continue
        picked[key] = oss_pkgs[key]
        for dep in oss_pkgs[key]["req"]:
            if dep.startswith("rpmlib(") or dep.startswith("config("):
                continue
            alts = alternatives(dep)
            if any(a in dvd_prov for a in alts):
                continue
            if any(k in picked for a in alts for k in oss_prov.get(a, ())):
                continue
            chosen = next((a for a in alts if a in oss_prov), None)
            if chosen is None and " if " in dep:
                continue                   # conditional on something no repository here carries
            if chosen is None:
                unresolved.append(dep)
                if not benign.search(dep):
                    broken[key] = dep      # this package cannot be installed right now
                continue
            ks = sorted(oss_prov[chosen], key=lambda k: (k[1] != "x86_64", k[0]))
            queue.append(ks[0][0] if ks[0][0] == chosen else chosen)
    for k, p in sorted(picked.items()):
        if k in broken:
            continue
        print(f"{p['name']}\t{p['arch']}\t{p['loc']}")
    for k, dep in sorted(broken.items()):
        print(f"BROKEN: {k[0]} needs {dep}", file=sys.stderr)
    if unresolved:
        print("UNRESOLVED: " + ", ".join(sorted(set(unresolved))), file=sys.stderr)


if __name__ == "__main__":
    main()
