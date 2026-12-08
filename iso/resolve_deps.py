#!/usr/bin/python3
"""Which packages must ride along on the AIWS ISO for an offline install?

  resolve_deps.py <dvd-primary.xml> <oss-primary.xml> [--also <primary.xml>=<repo-url>]... <pkg>... > list.tsv

Walks the Requires of <pkg>... through the full Tumbleweed OSS metadata and
keeps every package whose need is not already met by the DVD. Output:
name<TAB>arch<TAB>location-href (relative to the OSS repo; a full URL for packages from an
--also repository, e.g. non-oss for Steam).
Exact-version requirements ("typelib(GnomeDesktop) = 3.0") need a provider of that
version: the DVD's GnomeDesktop 4.0 does not count (Lutris needs 3.0).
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


def _evr(e):
    v, r = e.get("ver"), e.get("rel")
    return None if not v else (v, r)


def load(path, base=None, pkgs=None, provides=None, provver=None):
    """provver: (capability, package key) -> provided (ver, rel) set, per repository set."""
    pkgs = {} if pkgs is None else pkgs
    provides = {} if provides is None else provides
    provver = {} if provver is None else provver
    for _, el in ET.iterparse(path, events=("end",)):
        if el.tag != "{%s}package" % NS["c"]:
            continue
        arch = el.findtext("c:arch", namespaces=NS)
        if arch not in ARCH_OK:
            el.clear()
            continue
        name = el.findtext("c:name", namespaces=NS)
        fmt = el.find("c:format", NS)
        prov_e = list(fmt.iterfind("rpm:provides/rpm:entry", NS))
        prov = [e.get("name") for e in prov_e]
        prov += [f.text for f in el.iterfind("c:format/c:file", NS) if f.text]
        req_e = list(fmt.iterfind("rpm:requires/rpm:entry", NS))
        req = [e.get("name") for e in req_e]
        # requirements pinned to one version (flags EQ): name -> (ver, rel or None)
        req_eq = {e.get("name"): _evr(e) for e in req_e if e.get("flags") == "EQ" and _evr(e)}
        loc = el.find("c:location", NS).get("href")
        if base:
            loc = base.rstrip("/") + "/" + loc
        ver = el.find("c:version", NS)
        key = (name, arch)
        evr = (ver.get("ver"), ver.get("rel"))
        if key in pkgs and pkgs[key]["evr"] >= evr:
            el.clear()
            continue
        pkgs[key] = {"name": name, "arch": arch, "req": req, "req_eq": req_eq, "loc": loc, "evr": evr,
                     # e.g. ffmpeg-8-mini-libs: for openSUSE's build servers only, never installable
                     "build_only": "this-is-only-for-build-envs" in req}
        for p in prov + [name]:
            provides.setdefault(p, set()).add(key)
        provver[(name, key)] = {evr}
        for e in prov_e:
            if _evr(e) and e.get("flags") == "EQ":
                provver.setdefault((e.get("name"), key), set()).add(_evr(e))
        el.clear()
    return pkgs, provides, provver


def version_ok(provver, cap, key, want):
    """Does package `key` provide `cap` in version `want` (ver, rel|None)? Unversioned
    provides (and unknown versions) count as a match, as rpm would not."""
    if want is None:
        return True
    have = provver.get((cap, key))
    if not have:
        return False
    return any(v == want[0] and (want[1] is None or r == want[1]) for v, r in have)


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
    dvd_pkgs, dvd_prov, dvd_ver = load(sys.argv[1])
    oss_pkgs, oss_prov, oss_ver = load(sys.argv[2])
    rest, args = sys.argv[3:], []
    while rest:
        a = rest.pop(0)
        if a == "--also":             # another repository (non-oss): same index, full URLs
            path, url = rest.pop(0).split("=", 1)
            load(path, url, oss_pkgs, oss_prov, oss_ver)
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
    def walk():
        while queue:
            item = queue.pop()
            if isinstance(item, tuple):        # ("exact", name): the DVD has another version
                item = item[1]
            elif item in dvd_names or item in dvd_prov:
                continue                       # the DVD has it (a name, a library, a file)
            cands = [k for k in oss_prov.get(item, ()) if k in oss_pkgs]
            if not cands:
                unresolved.append(item)
                continue
            # never a build-servers-only package (ffmpeg-8-mini-libs for libavdevice.so.62:
            # OBS and Kdenlive then dropped out); prefer the package literally named like
            # the request, then x86_64
            cands.sort(key=lambda k: (oss_pkgs[k]["build_only"], k[0] != item, k[1] != "x86_64", k[0]))
            key = cands[0]
            if key in picked:
                continue
            picked[key] = oss_pkgs[key]
            for dep in oss_pkgs[key]["req"]:
                if dep.startswith("rpmlib(") or dep.startswith("config("):
                    continue
                alts = alternatives(dep)
                eq = oss_pkgs[key]["req_eq"].get(dep)          # exact version wanted (plain deps only)
                if any(version_ok(dvd_ver, a, k, eq) for a in alts for k in dvd_prov.get(a, ())):
                    continue
                if any(k in picked and version_ok(oss_ver, a, k, eq) for a in alts for k in oss_prov.get(a, ())):
                    continue
                if eq:
                    exact = sorted((k for k in oss_prov.get(dep, ()) if version_ok(oss_ver, dep, k, eq)),
                                   key=lambda k: (oss_pkgs[k]["build_only"], k[1] != "x86_64", k[0]))
                    if exact:
                        queue.append(("exact", exact[0][0]))  # that package, whatever the DVD has
                        continue
                chosen = next((a for a in alts if a in oss_prov), None)
                if chosen is None and " if " in dep:
                    continue                   # conditional on something no repository here carries
                if chosen is None:
                    unresolved.append(dep)
                    if not benign.search(dep):
                        broken[key] = dep      # this package cannot be installed right now
                    continue
                ks = sorted(oss_prov[chosen], key=lambda k: (oss_pkgs[k]["build_only"] if k in oss_pkgs else True,
                                                             k[1] != "x86_64", k[0]))
                queue.append(ks[0][0] if ks[0][0] == chosen else chosen)

    walk()
    # Conditional dependencies switched on by what we add: kinfocenter6 (on the DVD)
    # says "(clinfo if libOpenCL1)"; Wine pulls libOpenCL1 in, so clinfo must ride along
    # too, or the solver drops Wine (and Lutris with it). Repeat until nothing new.
    seen = set()
    while True:
        more = []
        for pk in list(dvd_pkgs.values()) + list(picked.values()):
            for dep in pk["req"]:
                d = dep.strip()
                if not d.startswith("(") or " if " not in d or (pk["name"], d) in seen:
                    continue
                then, cond = d[1:-1].split(" if ", 1)
                then = then.strip("() ").split(" ")[0]
                cond = cond.strip("() ").split(" ")[0]
                if not any(k in picked for k in oss_prov.get(cond, ())):
                    continue                    # the condition is not something we add
                seen.add((pk["name"], d))
                if then in dvd_prov or any(k in picked for k in oss_prov.get(then, ())):
                    continue
                if then in oss_prov:
                    more.append(then)
        if not more:
            break
        queue.extend(more)
        walk()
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
