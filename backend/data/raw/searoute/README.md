# Sea-lane network (from searoute-py)

Two data files copied unchanged from **searoute-py 1.6.0** (Gent Halili, Apache-2.0,
https://github.com/genthalili/searoute-py), folder `searoute/data/`:

| File | What it is |
|---|---|
| `marnet_dict.py` | The maritime network: about 9,700 points on the ocean and the sea lanes between them, with lengths in km and named passages (Panama, Suez, Gibraltar…). It is a Python file only because that is how searoute ships it; `scripts/build_sea_lanes.py` reads it as data (`ast.literal_eval`) and never runs it. |
| `ports.geojson` | About 4,000 ports with their UN/LOCODE. The first two letters of a LOCODE are the country's ISO code. |

searoute's network is based on Eurostat SeaRoute (https://github.com/eurostat/searoute), which
in turn is based on Oak Ridge National Laboratory's "Global Shipping Lane Network, World, 2000".

`LICENSE.txt` is searoute-py's license. Only `scripts/build_sea_lanes.py` reads these files; the
app uses the file it produces, `data/reference/sea_lanes.json`.
