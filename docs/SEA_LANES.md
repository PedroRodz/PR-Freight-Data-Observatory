# Sea lanes (prototype)

The map draws each transport mode the way that fits it. The **Transport mode** checkboxes in
the filters decide which are shown; there is no separate switch.

- **Maritime → sea lanes.** Each partner's sea trade follows a modeled route along real shipping
  lanes, starting at its departure port (circles with a blue ring). Routes that go the same way
  share segments, so they merge into trunks (all of Europe comes in on one Atlantic lane). Click
  a segment to list every partner it carries; click a partner in that list, or hover a departure
  port, to highlight its whole route.
- **Aerial and other → direct lines.** One straight line per partner, port and mode, from the
  partner's center point (plain gray circles). "Other" has no known mode, so a sea route would be
  a guess.

With both on, the partner circles and direct lines count only air and other trade, and the
departure ports and lanes count only sea trade, so nothing is counted twice.

## These routes are modeled

The Census data says which partner and which Puerto Rico port, never which way the ship went.
Each route is the **shortest path** on a shared sea-lane network from the partner's main port to
the Puerto Rico port it used. Real voyages can differ, and much Caribbean cargo is transshipped
through regional hubs, which is not modeled. The map says this under the map every time.

U.S. mainland trade has no Puerto Rico port in the source, so its sea lanes end at San Juan (its
direct lines go to the middle of the island, as before).

## How it is built

`backend/scripts/build_sea_lanes.py` runs once and writes `backend/data/reference/sea_lanes.json`
(about 240 KB, committed). The app only reads that file; nothing is routed at request time.

1. **Network**: searoute-py's maritime network (about 9,700 points on the ocean), in
   `backend/data/raw/searoute/` with its license. It is based on Eurostat SeaRoute and Oak Ridge
   National Laboratory's Global Shipping Lane Network. The Northwest Passage is avoided, as in
   searoute.
2. **Puerto Rico end**: each Puerto Rico port is attached to the nearest network point.
3. **Departure port** for each partner:
   - the port listed in `backend/data/reference/sea_lane_departures.csv`, a hand-picked main
     seaport for the ~65 partners that carry most of the trade (Jacksonville for district 18,
     Shanghai for China, Rotterdam for landlocked Switzerland…);
   - otherwise the partner's own port with the shortest sea distance to San Juan, skipping river
     ports far from the network and ports whose country label disagrees with their code;
   - landlocked countries without a listed port use the nearest usable port of any country
     (`via_other_country: true`).
4. **Routes**: shortest path (Dijkstra, km) from every partner to every Puerto Rico port.
5. **Segments**: consecutive pieces of lane used by exactly the same set of routes are merged into
   one segment, so each segment is one clickable line with one partner list.

To rebuild after changing a reference file (from the `backend` folder):

```
pip install numpy          # only this script needs it; the app does not
python -m scripts.build_sea_lanes
```

It prints which partners depart through another country's port. Then run the tests.

## API

`GET /api/v1/map/lanes` and `GET /api/v1/map/lanes/{segment_id}`, with the usual filters. See
`docs/API_CONTRACT.md`. `backend/tests/test_lanes.py` checks that every mapped partner with sea
trade has a route, that routes are continuous lines, and that the value on every segment equals
the sum of the maritime flows whose route uses it.

## Known limits

- Routes are shortest paths, not real voyages, and transshipment isn't modeled.
- The network is coarse near Puerto Rico, so the last stretch into each port is fairly straight.
- Inland U.S. districts (Chicago, St. Louis, Dallas…) start at the nearest U.S. seaport, which can
  be a Great Lakes port.
- Routes across the Pacific leave the right edge of the map and come back on the left.
