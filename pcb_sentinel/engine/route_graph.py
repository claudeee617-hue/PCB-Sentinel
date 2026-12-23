"""Route graph: per-net connectivity over pads, tracks, vias and zone fills."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..ir import Board, Pad, Track, Via
from .geometry import (item_distance, pad_copper_item, point_in_poly, point_seg_dist, point_touches_poly,
                       poly_bbox, rect_pad_item)


class _UF:
    def __init__(self):
        self.p = {}

    def add(self, a):
        if a not in self.p:
            self.p[a] = a

    def find(self, a):
        self.add(a)
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


@dataclass
class NetComponent:
    pads: list[int] = field(default_factory=list)      # indices into net pads
    tracks: list[int] = field(default_factory=list)    # indices into net tracks
    vias: list[int] = field(default_factory=list)
    zones: list[int] = field(default_factory=list)
    layers: set[str] = field(default_factory=set)


@dataclass
class NetGraph:
    net: str
    pads: list[Pad] = field(default_factory=list)
    tracks: list[Track] = field(default_factory=list)
    vias: list[Via] = field(default_factory=list)
    components: list[NetComponent] = field(default_factory=list)
    dangling_endpoints: list[dict] = field(default_factory=list)
    orphan_components: list[NetComponent] = field(default_factory=list)
    open_components: list[NetComponent] = field(default_factory=list)
    connected: bool = True
    unrouted: bool = False


@dataclass
class RouteGraph:
    nets: dict[str, NetGraph] = field(default_factory=dict)
    copper_layers: list[str] = field(default_factory=list)
    stats: dict = field(default_factory=dict)

    @classmethod
    def build(cls, board: Board) -> "RouteGraph":
        rg = cls(copper_layers=list(board.copper_layers))
        copper = list(board.copper_layers)
        layer_index = {l: i for i, l in enumerate(copper)}

        # group by net name
        pads_by_net: dict[str, list[Pad]] = {}
        for fp in board.footprints:
            for p in fp.pads:
                if p.net_name:
                    pads_by_net.setdefault(p.net_name, []).append(p)
        tracks_by_net: dict[str, list[Track]] = {}
        for t in board.tracks:
            if t.net_name:
                tracks_by_net.setdefault(t.net_name, []).append(t)
        vias_by_net: dict[str, list[Via]] = {}
        for v in board.vias:
            if v.net_name:
                vias_by_net.setdefault(v.net_name, []).append(v)
        zones_by_net: dict[str, list] = {}
        for z in board.zones:
            if z.keepout or not z.net_name:
                continue
            zones_by_net.setdefault(z.net_name, []).append(z)

        all_nets = set(pads_by_net) | set(tracks_by_net) | set(vias_by_net) | set(zones_by_net)
        for net in sorted(all_nets):
            ng = NetGraph(net=net, pads=pads_by_net.get(net, []), tracks=tracks_by_net.get(net, []),
                          vias=vias_by_net.get(net, []))
            zones = zones_by_net.get(net, [])
            uf = _UF()
            # nodes
            for i, p in enumerate(ng.pads):
                uf.add(("P", i))
            for i, t in enumerate(ng.tracks):
                for j in range(len(t.pts)):
                    uf.add(("T", i, j))
            for i, v in enumerate(ng.vias):
                uf.add(("V", i))
            for zi, z in enumerate(zones):
                for layer, polys in z.filled.items():
                    for pi in range(len(polys)):
                        uf.add(("Z", zi, layer, pi))

            def pad_layers(p: Pad) -> list[str]:
                if p.ptype in ("thru_hole", "np_thru_hole"):
                    return copper
                return [l for l in p.layers if l in layer_index]

            def via_layers(v: Via) -> list[str]:
                if len(v.layers) >= 2 and v.layers[0] in layer_index and v.layers[-1] in layer_index:
                    a, b = sorted((layer_index[v.layers[0]], layer_index[v.layers[-1]]))
                    return copper[a:b + 1]
                return copper

            # track internal polyline connectivity
            for i, t in enumerate(ng.tracks):
                for j in range(len(t.pts) - 1):
                    uf.union(("T", i, j), ("T", i, j + 1))
            # track-track touching: endpoint on other track (same layer)
            for i, ti in enumerate(ng.tracks):
                for j, tj in enumerate(ng.tracks):
                    if i == j or ti.layer != tj.layer:
                        continue
                    for ei, ep in ((0, ti.pts[0]), (len(ti.pts) - 1, ti.pts[-1])):
                        for k in range(len(tj.pts) - 1):
                            a, b = tj.pts[k], tj.pts[k + 1]
                            # Copper of the two segments overlaps when the gap is
                            # below the two half widths, so a small snap gap is
                            # still one connection.
                            if point_seg_dist(ep[0], ep[1], a[0], a[1], b[0], b[1]) <= 0.01 + (ti.width + tj.width) / 2:
                                uf.union(("T", i, ei), ("T", j, k))
            # track-pad: real copper overlap, not just an endpoint near the pad.
            # A track that passes straight over a pad is connected in KiCad even
            # when both of its endpoints are far from the pad centre.
            for i, t in enumerate(ng.tracks):
                segs = []
                for j in range(len(t.pts) - 1):
                    a, b = t.pts[j], t.pts[j + 1]
                    segs.append((j, {"kind": "seg", "x1": a[0], "y1": a[1], "x2": b[0], "y2": b[1],
                                     "hw": max(t.width, 0.0) / 2.0}))
                for pi, p in enumerate(ng.pads):
                    if t.layer not in pad_layers(p):
                        continue
                    pad_item = pad_copper_item(p)
                    for j, seg in segs:
                        if item_distance(seg, pad_item) <= 0.02:
                            uf.union(("T", i, j), ("P", pi))
            # track-via: real copper overlap along the whole track
            for i, t in enumerate(ng.tracks):
                for vi, v in enumerate(ng.vias):
                    if t.layer not in via_layers(v):
                        continue
                    via_item = {"kind": "circle", "cx": v.x, "cy": v.y, "r": v.size / 2.0}
                    for j in range(len(t.pts) - 1):
                        a, b = t.pts[j], t.pts[j + 1]
                        seg = {"kind": "seg", "x1": a[0], "y1": a[1], "x2": b[0], "y2": b[1],
                               "hw": max(t.width, 0.0) / 2.0}
                        if item_distance(seg, via_item) <= 0.02:
                            uf.union(("T", i, j), ("V", vi))
                            break
            # pad-pad: overlapping copper pads with one number (for example a
            # thermal pad built from several pads) are one connection in KiCad.
            for pi, pa in enumerate(ng.pads):
                for pj in range(pi + 1, len(ng.pads)):
                    pb = ng.pads[pj]
                    if not (set(pad_layers(pa)) & set(pad_layers(pb))):
                        continue
                    ia = rect_pad_item(pa.x, pa.y, pa.w, pa.h, pa.rot, pa.rratio)
                    ib = rect_pad_item(pb.x, pb.y, pb.w, pb.h, pb.rot, pb.rratio)
                    if item_distance(ia, ib) <= 0.02:
                        uf.union(("P", pi), ("P", pj))
            # via-pad: via center inside pad (same net) -> connect
            for vi, v in enumerate(ng.vias):
                for pi, p in enumerate(ng.pads):
                    if math.hypot(v.x - p.x, v.y - p.y) <= max(p.w, p.h) / 2 + 0.02:
                        uf.union(("V", vi), ("P", pi))
            # via-via overlapping
            for vi, v in enumerate(ng.vias):
                for vj, w in enumerate(ng.vias):
                    if vi < vj and math.hypot(v.x - w.x, v.y - w.y) <= (v.size + w.size) / 2:
                        uf.union(("V", vi), ("V", vj))
            # zones: connect pads and track endpoints inside filled polygons
            for zi, z in enumerate(zones):
                for layer, polys in z.filled.items():
                    for pi, poly in enumerate(polys):
                        znode = ("Z", zi, layer, pi)
                        zb = poly_bbox(poly)
                        for pidx, p in enumerate(ng.pads):
                            if layer not in pad_layers(p):
                                continue
                            r = max(p.w, p.h) / 2.0
                            if (p.x < zb[0] - r or p.x > zb[2] + r or p.y < zb[1] - r or p.y > zb[3] + r):
                                continue
                            if point_touches_poly(p.x, p.y, r, poly):
                                uf.union(znode, ("P", pidx))
                        for tidx, t in enumerate(ng.tracks):
                            if t.layer != layer:
                                continue
                            for ei, ep in ((0, t.pts[0]), (len(t.pts) - 1, t.pts[-1])):
                                if point_in_poly(ep[0], ep[1], poly):
                                    uf.union(znode, ("T", tidx, ei))
                        # A via stitched into a zone is a connection too. Without
                        # this, GND pads that reach the zone only through a via
                        # looked like open connections.
                        for vidx, v in enumerate(ng.vias):
                            if layer not in via_layers(v):
                                continue
                            r = v.size / 2.0
                            if (v.x < zb[0] - r or v.x > zb[2] + r or v.y < zb[1] - r or v.y > zb[3] + r):
                                continue
                            if point_touches_poly(v.x, v.y, r, poly):
                                uf.union(znode, ("V", vidx))

            # zone-zone: two filled polygons of this net that overlap on one layer are
            # the same copper. KiCad often keeps a small extra zone on a connector pad
            # inside a big pour; without this union the pad looked like a lone island.
            zpoly = [(zi, layer, pi, poly, poly_bbox(poly))
                     for zi, z in enumerate(zones) for layer, polys in z.filled.items()
                     for pi, poly in enumerate(polys) if len(poly) >= 3]
            for a in range(len(zpoly)):
                za, la, pa, polya, ba = zpoly[a]
                for b in range(a + 1, len(zpoly)):
                    zb, lb, pb, polyb, bb = zpoly[b]
                    if la != lb:
                        continue
                    if ba[0] > bb[2] + 0.02 or bb[0] > ba[2] + 0.02 or ba[1] > bb[3] + 0.02 or bb[1] > ba[3] + 0.02:
                        continue
                    small, large = (polya, polyb) if len(polya) <= len(polyb) else (polyb, polya)
                    touch = any(point_in_poly(x, y, large) for x, y in small)
                    if not touch:
                        step = max(1, len(small) // 200)
                        touch = any(point_in_poly(x, y, large) for x, y in small[::step])
                    if touch:
                        uf.union(("Z", za, la, pa), ("Z", zb, lb, pb))

            # collect components
            comps: dict = {}
            for i, p in enumerate(ng.pads):
                r = uf.find(("P", i))
                comps.setdefault(r, NetComponent()).pads.append(i)
            for i, t in enumerate(ng.tracks):
                r = uf.find(("T", i, 0))
                c = comps.setdefault(r, NetComponent())
                if i not in c.tracks:
                    c.tracks.append(i)
                c.layers.add(t.layer)
            for i, v in enumerate(ng.vias):
                r = uf.find(("V", i))
                c = comps.setdefault(r, NetComponent())
                if i not in c.vias:
                    c.vias.append(i)
                c.layers.update(via_layers(v))
            for zi, z in enumerate(zones):
                for layer, polys in z.filled.items():
                    for pi in range(len(polys)):
                        r = uf.find(("Z", zi, layer, pi))
                        c = comps.setdefault(r, NetComponent())
                        if zi not in c.zones:
                            c.zones.append(zi)
                        c.layers.add(layer)
            ng.components = list(comps.values())

            # dangling endpoints: a track endpoint that touches no pad, via, zone or other track copper
            for i, t in enumerate(ng.tracks):
                for ei, ep in ((0, t.pts[0]), (len(t.pts) - 1, t.pts[-1])):
                    ex, ey = ep
                    connected = False
                    for p in ng.pads:
                        if t.layer in pad_layers(p):
                            if math.hypot(ex - p.x, ey - p.y) <= max(p.w, p.h) / 2 + t.width / 2 + 0.02:
                                connected = True
                                break
                    if not connected:
                        for v in ng.vias:
                            if t.layer in via_layers(v) and math.hypot(ex - v.x, ey - v.y) <= v.size / 2 + t.width / 2 + 0.02:
                                connected = True
                                break
                    if not connected:
                        for j, o in enumerate(ng.tracks):
                            if j == i or o.layer != t.layer:
                                continue
                            if point_seg_dist(ex, ey, o.pts[0][0], o.pts[0][1], o.pts[-1][0], o.pts[-1][1]) <= t.width / 2 + o.width / 2 + 0.02:
                                connected = True
                                break
                            for k in range(len(o.pts) - 1):
                                a, b = o.pts[k], o.pts[k + 1]
                                if point_seg_dist(ex, ey, a[0], a[1], b[0], b[1]) <= t.width / 2 + o.width / 2 + 0.02:
                                    connected = True
                                    break
                            if connected:
                                break
                    if not connected:
                        for z in zones:
                            if z.keepout:
                                continue
                            for layer, polys in z.filled.items():
                                if layer != t.layer:
                                    continue
                                for poly in polys:
                                    if point_in_poly(ex, ey, poly):
                                        connected = True
                                        break
                                if connected:
                                    break
                            if connected:
                                break
                    if not connected:
                        ng.dangling_endpoints.append({
                            "track": i, "x": ex, "y": ey, "layer": t.layer,
                            "width": t.width, "line": t.line,
                        })
            # orphan components: copper with no pads
            ng.orphan_components = [c for c in ng.components if not c.pads and (c.tracks or c.vias)]
            # open detection
            pad_comps = [c for c in ng.components if c.pads]
            if len(ng.pads) >= 2:
                if len(pad_comps) > 1:
                    ng.connected = False
                    largest = max(pad_comps, key=lambda c: len(c.pads))
                    ng.open_components = [c for c in pad_comps if c is not largest]
                    if not ng.tracks and not ng.vias and not any(z.filled for z in zones):
                        ng.unrouted = True
                elif len(pad_comps) == 1:
                    ng.connected = True
                else:
                    ng.connected = False
            rg.nets[net] = ng

        rg.stats = {
            "nets": len(rg.nets),
            "eligible_nets": sum(1 for ng in rg.nets.values() if len(ng.pads) >= 2),
            "pads": sum(len(ng.pads) for ng in rg.nets.values()),
            "tracks": sum(len(ng.tracks) for ng in rg.nets.values()),
            "vias": sum(len(ng.vias) for ng in rg.nets.values()),
            "segments": sum(len(t.pts) - 1 for ng in rg.nets.values() for t in ng.tracks),
            "open_nets": sum(1 for ng in rg.nets.values() if not ng.connected),
            "orphan_components": sum(len(ng.orphan_components) for ng in rg.nets.values()),
            "dangling_endpoints": sum(len(ng.dangling_endpoints) for ng in rg.nets.values()),
        }
        return rg
