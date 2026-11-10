"""
build_sea_lanes.py
Builds data/reference/sea_lanes.json: a modeled sea route from every trading partner to every
Puerto Rico port, drawn on a shared sea-lane network so routes going the same way share their
segments (that is what lets the map merge them into trunks instead of drawing spaghetti).

THESE ARE MODELED ROUTES. The Census data says which country and which Puerto Rico port, never
which way the ship went. Each route is the shortest path on the network, so it is "the usual
sea lane", not a voyage. Transshipment through regional hubs is not modeled.

Inputs
  data/raw/searoute/marnet_dict.py     sea-lane network (searoute-py, Apache-2.0), read as data
  data/raw/searoute/ports.geojson      world ports with UN/LOCODEs (first 2 letters = ISO country)
  data/reference/countries.csv         partner countries (ISO code, centroid)
  data/reference/us_districts.csv      U.S. mainland customs districts (approximate point)
  data/reference/ports.csv             Puerto Rico ports
  data/reference/sea_lane_departures.csv   main seaport for the partners that carry most of the
                                       trade (hand-picked; the rules below pick badly for big countries)

How a route is chosen
  1. Puerto Rico end: each PR port is attached to the nearest network point. Mainland trade
     (PR-ALL, port not reported) uses San Juan, where most mainland cargo arrives.
  2. Partner end (the modeled departure port):
     - If sea_lane_departures.csv names a port for the partner, that port.
     - Otherwise the partner's own ports are candidates (ports with terminals preferred), and the
       one with the shortest sea distance to San Juan wins. Ports more than 150 km from the
       network (river ports such as Daqing) and ports whose country label disagrees with their
       LOCODE are skipped.
     - Landlocked or port-less countries use the nearest port of any country (flagged).
     - U.S. districts use U.S. seaports within 250 km of the district's point, else the 8 nearest.
  3. Shortest path on the network (Dijkstra), avoiding the Northwest Passage like searoute does.

Output (data/reference/sea_lanes.json)
  segments  [{id, coords}]   merged pieces of lane: consecutive network edges used by exactly
                             the same set of routes become one segment (one clickable line)
  routes    {"<partner_id>|<port_id>": [segment ids, partner end first]}
  starts    {partner_id: {port, locode, country_iso, lon, lat, via_other_country}}
  meta      sources, method, and counts

Usage (from the backend folder):
    pip install numpy          # only this script needs it; the app does not
    python -m scripts.build_sea_lanes
"""

import ast
import csv
import heapq
import json
import math
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import numpy as np

BACKEND = Path(__file__).resolve().parent.parent
DATA = BACKEND / "data"
RAW = DATA / "raw" / "searoute"
OUT = DATA / "reference" / "sea_lanes.json"

AVOID_PASSAGES = {"northwest"}      # searoute's default restriction
US_DISTRICT_RADIUS_KM = 250
MAX_GAP_KM = 150                    # a port farther than this from the network is inland (river port)
MAINLAND_PORT = "PR-SJU-SEA"        # PR-ALL (mainland trade, port not reported) is drawn to San Juan
EARTH_KM = 6371.0


def haversine_km(lon1, lat1, lon2, lat2):
    lon1, lat1, lon2, lat2 = map(np.radians, (lon1, lat1, lon2, lat2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_KM * np.arcsin(np.sqrt(a))


# ── inputs ─────────────────────────────────────────────────────────────
def load_network():
    """Undirected graph {node: {neighbor: km}}. Nodes are (lon, lat) tuples."""
    tree = ast.parse((RAW / "marnet_dict.py").read_text(encoding="utf-8"))
    values = {t.targets[0].id: ast.literal_eval(t.value) for t in tree.body}
    graph = defaultdict(dict)
    for u, nbrs in values["edge_list"].items():
        for v, attrs in nbrs.items():
            if attrs.get("passage") in AVOID_PASSAGES:
                continue
            graph[u][v] = graph[v][u] = float(attrs.get("weight", 0.0))
    return graph


def load_world_ports():
    """Ports, with a flag for ones whose country label disagrees with their LOCODE.

    A port is trusted for ISO code X when X is the usual LOCODE prefix of ports with the same
    country label (catches entries like 'CHERN', Chernihiv in Ukraine, filed under CH)."""
    feats = json.loads((RAW / "ports.geojson").read_text(encoding="utf-8"))["features"]
    ports = [{"name": f["properties"]["name"], "locode": f["properties"]["port"],
              "iso": f["properties"]["port"][:2], "cty": f["properties"]["cty"],
              "terminal": f["properties"].get("t") == 1.0,
              "lon": f["geometry"]["coordinates"][0], "lat": f["geometry"]["coordinates"][1]} for f in feats]
    usual = defaultdict(Counter)
    for p in ports:
        usual[p["cty"]][p["iso"]] += 1
    for p in ports:
        p["label_ok"] = usual[p["cty"]].most_common(1)[0][0] == p["iso"]
    return ports


def read_csv(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


# ── routing ────────────────────────────────────────────────────────────
def dijkstra(graph, source):
    dist, prev = {source: 0.0}, {}
    heap = [(0.0, source)]
    while heap:
        d, u = heapq.heappop(heap)
        if d > dist[u]:
            continue
        for v, w in graph[u].items():
            nd = d + w
            if nd < dist.get(v, math.inf):
                dist[v], prev[v] = nd, u
                heapq.heappush(heap, (nd, v))
    return dist, prev


def path_to(prev, start, source):
    """Nodes from start to source, following the shortest-path tree rooted at source."""
    nodes = [start]
    while nodes[-1] != source:
        nodes.append(prev[nodes[-1]])
    return nodes


class Snapper:
    def __init__(self, graph):
        self.nodes = list(graph)
        self.lon = np.array([n[0] for n in self.nodes])
        self.lat = np.array([n[1] for n in self.nodes])

    def nearest(self, lon, lat):
        d = haversine_km(self.lon, self.lat, lon, lat)
        i = int(np.argmin(d))
        return self.nodes[i], float(d[i])


def choose_start(candidates, snap, dist_to_sj, max_gap=MAX_GAP_KM):
    """The candidate port with the shortest total sea distance to San Juan."""
    best = None
    for p in candidates:
        node, gap = snap.nearest(p["lon"], p["lat"])
        if node not in dist_to_sj or gap > max_gap:
            continue
        total = dist_to_sj[node] + gap
        if best is None or total < best[0]:
            best = (total, p, node)
    return best


def unwrap(coords):
    """Keep a line continuous across the date line (MapLibre draws longitudes beyond ±180)."""
    out = [list(coords[0])]
    for lon, lat in coords[1:]:
        prev = out[-1][0]
        while lon - prev > 180:
            lon -= 360
        while lon - prev < -180:
            lon += 360
        out.append([round(lon, 4), round(lat, 4)])
    out[0] = [round(out[0][0], 4), round(out[0][1], 4)]
    return [c for i, c in enumerate(out) if i == 0 or c != out[i - 1]]   # drop repeated points


def build():
    graph = load_network()
    snap = Snapper(graph)
    world_ports = load_world_ports()
    by_locode = {p["locode"]: p for p in world_ports}
    by_iso = defaultdict(list)
    for p in world_ports:
        if p["label_ok"]:
            by_iso[p["iso"]].append(p)
    pinned = {r["partner_id"]: r for r in read_csv(DATA / "reference" / "sea_lane_departures.csv")}
    missing = [r["locode"] for r in pinned.values() if r["locode"] not in by_locode]
    if missing:
        raise SystemExit(f"sea_lane_departures.csv: unknown LOCODE(s) {missing}")

    # 1. Puerto Rico ends
    pr_ports = {r["port_id"]: r for r in read_csv(DATA / "reference" / "ports.csv") if r["port_id"] != "PR-ALL"}
    pr_node = {pid: snap.nearest(float(r["lon"]), float(r["lat"]))[0] for pid, r in pr_ports.items()}
    pr_node["PR-ALL"] = pr_node[MAINLAND_PORT]
    pr_point = {pid: (float(r["lon"]), float(r["lat"])) for pid, r in pr_ports.items()}
    pr_point["PR-ALL"] = pr_point[MAINLAND_PORT]
    trees = {node: dijkstra(graph, node) for node in set(pr_node.values())}
    dist_to_sj = trees[pr_node[MAINLAND_PORT]][0]

    # 2. Partner ends
    partners = []
    for r in read_csv(DATA / "reference" / "countries.csv"):
        if r["lat"] and r["lon"]:
            partners.append({"id": r["iso"], "iso": r["iso"], "lon": float(r["lon"]), "lat": float(r["lat"])})
    for r in read_csv(DATA / "reference" / "us_districts.csv"):
        if r["lat"] and r["lon"] and r["partner_id"] != "US-UNSPEC":
            partners.append({"id": r["partner_id"], "iso": "US", "lon": float(r["lon"]), "lat": float(r["lat"]), "district": True})

    starts, start_node, problems = {}, {}, []
    for pt in partners:
        own = by_iso.get(pt["iso"], [])
        if pt["id"] in pinned:
            port = by_locode[pinned[pt["id"]]["locode"]]
            node, _ = snap.nearest(port["lon"], port["lat"])
            start_node[pt["id"]] = node
            starts[pt["id"]] = {"port": port["name"], "locode": port["locode"], "country_iso": port["iso"],
                                "lon": round(port["lon"], 4), "lat": round(port["lat"], 4),
                                "via_other_country": port["iso"] != pt["iso"], "pinned": True}
            continue
        if pt.get("district"):
            usable = [p for p in own if snap.nearest(p["lon"], p["lat"])[1] <= MAX_GAP_KM]
            usable.sort(key=lambda p: haversine_km(p["lon"], p["lat"], pt["lon"], pt["lat"]))
            near = [p for p in usable if haversine_km(p["lon"], p["lat"], pt["lon"], pt["lat"]) <= US_DISTRICT_RADIUS_KM]
            if not near:   # inland district: the closest few U.S. seaports
                near = usable[:8]
            candidates = [p for p in near if p["terminal"]] or near
        else:
            candidates = [p for p in own if p["terminal"]] or own
        via_other = False
        best = choose_start(candidates, snap, dist_to_sj) if candidates else None
        if best is None:   # landlocked, no port listed, or only river ports: nearest usable port anywhere
            nearest = sorted((p for p in world_ports if p["label_ok"]),
                             key=lambda p: haversine_km(p["lon"], p["lat"], pt["lon"], pt["lat"]))
            for p in nearest[:40]:
                best = choose_start([p], snap, dist_to_sj)
                if best:
                    break
            via_other = bool(best) and best[1]["iso"] != pt["iso"]
        if best is None:
            problems.append(pt["id"])
            continue
        _, port, node = best
        start_node[pt["id"]] = node
        starts[pt["id"]] = {"port": port["name"], "locode": port["locode"], "country_iso": port["iso"],
                            "lon": round(port["lon"], 4), "lat": round(port["lat"], 4),
                            "via_other_country": via_other, "pinned": False}

    # 3. Routes as lists of edges; each edge remembers which routes use it.
    #    Short straight "connector" edges join the real port points to the network.
    edge_routes = defaultdict(set)
    route_edges = {}
    for pid, s in starts.items():
        for port_id, end in pr_node.items():
            _, prev = trees[end]
            nodes = [(s["lon"], s["lat"])] + path_to(prev, start_node[pid], end) + [pr_point[port_id]]
            nodes = [n for i, n in enumerate(nodes) if i == 0 or n != nodes[i - 1]]
            key = f"{pid}|{port_id}"
            edges = [(a, b) for a, b in zip(nodes, nodes[1:])]
            route_edges[key] = edges
            for a, b in edges:
                edge_routes[frozenset((a, b))].add(key)

    # 4. Merge edges into segments: walk each route and start a new segment whenever the set of
    #    routes using the edge changes, or a segment with that edge already exists.
    seg_of_edge, segments, routes = {}, [], {}
    for key, edges in route_edges.items():
        ids = []
        current = None
        for a, b in edges:
            e = frozenset((a, b))
            if e in seg_of_edge:
                sid = seg_of_edge[e]
                if not ids or ids[-1] != sid:
                    ids.append(sid)
                current = None
                continue
            if current is not None and edge_routes[e] == current["routes"] and current["coords"][-1] == a:
                current["coords"].append(b)
                seg_of_edge[e] = current["id"]
                continue
            current = {"id": len(segments), "coords": [a, b], "routes": edge_routes[e]}
            segments.append(current)
            seg_of_edge[e] = current["id"]
            ids.append(current["id"])
        routes[key] = ids

    # Some segments were created mid-way through another route; make sure every route lists
    # every segment it passes through, in order, without repeats.
    for key, edges in route_edges.items():
        ids = []
        for a, b in edges:
            sid = seg_of_edge[frozenset((a, b))]
            if not ids or ids[-1] != sid:
                ids.append(sid)
        routes[key] = ids

    out = {
        "meta": {
            "generated_on": date.today().isoformat(),
            "method": "Shortest path on the searoute-py sea-lane network (Dijkstra, km), avoiding the "
                      "Northwest Passage. Partner departure = the main port listed in sea_lane_departures.csv, "
                      "else the partner's port with the shortest sea distance to San Juan. "
                      "MODELED: Census data does not record routes.",
            "sources": ["searoute-py 1.6.0 (Apache-2.0): data/raw/searoute/",
                        "data/reference/sea_lane_departures.csv", "data/reference/countries.csv", "data/reference/us_districts.csv", "data/reference/ports.csv"],
            "mainland_trade_drawn_to": MAINLAND_PORT,
            "counts": {"partners_routed": len(starts), "partners_without_route": problems,
                       "routes": len(routes), "segments": len(segments)},
        },
        "starts": starts,
        "routes": routes,
        "segments": [{"id": s["id"], "coords": unwrap(s["coords"])} for s in segments],
    }
    OUT.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    return out


if __name__ == "__main__":
    result = build()
    c = result["meta"]["counts"]
    print(f"Wrote {OUT.relative_to(BACKEND)}: {c['partners_routed']} partners routed, "
          f"{c['routes']} routes, {c['segments']} segments.")
    if c["partners_without_route"]:
        print("No route found for:", ", ".join(c["partners_without_route"]))
    via = sorted(k for k, s in result["starts"].items() if s["via_other_country"])
    if via:
        print("Departure through another country's port (landlocked or no port listed):", ", ".join(via))
