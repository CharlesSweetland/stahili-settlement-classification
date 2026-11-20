"""A self-contained interactive map: maps/kenya_settlement_h3r7.html.

deck.gl draws the H3 cells straight from their ids over a MapLibre basemap
(CARTO Positron). Every inhabited cell is embedded; uninhabited cells are left
off to keep the file small. Open it in a browser; GitHub will not render it.
"""
from __future__ import annotations

import json

import pandas as pd

from . import config as C
from .classify import DETAIL

COLORS = {
    "urban_centre": [123, 30, 52], "urban_town": [196, 69, 54],
    "peri_urban_fringe": [242, 153, 74], "peri_urban_settlement": [247, 201, 72],
    "rural_village": [120, 170, 110], "rural_dispersed": [196, 220, 180], "uninhabited": [240, 240, 240],
}
LABELS = {
    "urban_centre": "Urban centre", "urban_town": "Town",
    "peri_urban_fringe": "Peri-urban fringe", "peri_urban_settlement": "Peri-urban settlement",
    "rural_village": "Rural village", "rural_dispersed": "Dispersed rural", "uninhabited": "Uninhabited",
}

TEMPLATE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Kenya settlement types</title>
<link href="https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.css" rel="stylesheet">
<script src="https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.js"></script>
<script src="https://unpkg.com/h3-js@4.1.0/dist/h3-js.umd.js"></script>
<script src="https://unpkg.com/deck.gl@9.1.14/dist.min.js"></script>
<style>
 :root{--bg:#fff;--fg:#1f2328;--muted:#59636e;--card:rgba(255,255,255,.95);--line:#d0d7de}
 @media (prefers-color-scheme: dark){:root{--bg:#0d1117;--fg:#e6edf3;--muted:#9198a1;--card:rgba(22,27,34,.95);--line:#30363d}}
 html,body{margin:0;height:100%;background:var(--bg);color:var(--fg);font:14px/1.4 system-ui,-apple-system,Segoe UI,sans-serif}
 #map{position:absolute;inset:0}
 .panel{position:absolute;top:12px;left:12px;max-width:320px;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 14px;box-shadow:0 2px 8px rgba(0,0,0,.12)}
 .panel h1{font-size:16px;margin:0 0 4px}.panel p{margin:4px 0;color:var(--muted);font-size:12px}
 .row{display:flex;align-items:center;gap:8px;margin:3px 0;cursor:pointer;user-select:none}
 .sw{width:14px;height:14px;border-radius:3px;flex:none;border:1px solid rgba(0,0,0,.15)}
 .row.off{opacity:.35}.row span.n{margin-left:auto;color:var(--muted);font-variant-numeric:tabular-nums}
 .mode{display:flex;gap:6px;margin:8px 0}.mode button{flex:1;padding:4px;border:1px solid var(--line);background:transparent;color:var(--fg);border-radius:6px;cursor:pointer}
 .mode button.on{background:var(--fg);color:var(--bg)}
 #tip{position:absolute;pointer-events:none;background:var(--card);border:1px solid var(--line);border-radius:6px;padding:6px 8px;font-size:12px;display:none;max-width:260px}
 @media (max-width:600px){.panel{left:8px;right:8px;max-width:none;top:auto;bottom:8px}}
</style></head><body>
<div id="map"></div>
<div class="panel">
 <h1>Kenya settlement types</h1>
 <p>Every H3 resolution-7 cell (~5 km&sup2;) classed from building footprints and access to services. __STATS__</p>
 <div class="mode"><button id="m-class" class="on">Class</button><button id="m-score">Urbanity score</button></div>
 <div id="legend"></div>
 <p>Sources: Overture Maps (buildings, places), OpenStreetMap, WorldPop, GHSL, Maina et al. 2019. Method: github README.</p>
</div>
<div id="tip"></div>
<script>
const DATA = __DATA__;
const DETAIL = __DETAIL__;
const COLORS = __COLORS__;
const LABELS = __LABELS__;
const counts = DETAIL.map((_, i) => DATA.filter(r => r[1] === i).length);
let hidden = new Set([DETAIL.indexOf('uninhabited')]);
let mode = 'class';
const legend = document.getElementById('legend');
DETAIL.forEach((k, i) => {
  if (k === 'uninhabited') return;
  const el = document.createElement('div');
  el.className = 'row';
  el.innerHTML = `<div class="sw" style="background:rgb(${COLORS[k].join(',')})"></div>${LABELS[k]}<span class="n">${counts[i].toLocaleString()}</span>`;
  el.onclick = () => { hidden.has(i) ? hidden.delete(i) : hidden.add(i); el.classList.toggle('off'); render(); };
  legend.appendChild(el);
});
function scoreColor(s){const t=s/100;return [Math.round(255*(1-t)+40*t),Math.round(247*(1-t)+20*t),Math.round(236*(1-t)+90*t)];}
const map = new maplibregl.Map({container:'map',style:'https://basemaps.cartocdn.com/gl/positron-gl-style/style.json',center:[37.9,0.2],zoom:5.6});
const overlay = new deck.MapboxOverlay({layers:[]});
map.addControl(overlay); map.addControl(new maplibregl.NavigationControl(),'top-right');
const tip = document.getElementById('tip');
function render(){
  overlay.setProps({layers:[new deck.H3HexagonLayer({
    id:'cells', data: DATA.filter(r => !hidden.has(r[1])), getHexagon:r=>r[0], extruded:false, pickable:true, stroked:false,
    getFillColor:r=> mode==='class' ? [...COLORS[DETAIL[r[1]]],200] : [...scoreColor(r[2]),210],
    updateTriggers:{getFillColor:[mode]},
    onHover:info=>{ if(!info.object){tip.style.display='none';return;} const r=info.object;
      tip.style.display='block'; tip.style.left=(info.x+12)+'px'; tip.style.top=(info.y+12)+'px';
      tip.innerHTML=`<b>${LABELS[DETAIL[r[1]]]}</b>${r[6]?' &middot; '+r[6]:''}<br>Urbanity ${r[2]} / 100<br>${r[3].toLocaleString()} buildings &middot; ~${r[4].toLocaleString()} people<br>Core services within 5 km: ${r[5]} of 4<br><span style="color:var(--muted)">${r[0]}</span>`; }
  })]});
}
document.getElementById('m-class').onclick=e=>{mode='class';e.target.classList.add('on');document.getElementById('m-score').classList.remove('on');render();};
document.getElementById('m-score').onclick=e=>{mode='score';e.target.classList.add('on');document.getElementById('m-class').classList.remove('on');render();};
render();
</script></body></html>
"""


def write(d: pd.DataFrame) -> None:
    C.MAPS.mkdir(parents=True, exist_ok=True)
    keep = d[d["settlement_detail"] != "uninhabited"]
    area = keep["urban_area"] if "urban_area" in keep.columns else pd.Series("", index=keep.index)
    rows = [
        [h, DETAIL.index(det), float(s), int(b), int(round(p)), int(c), a if isinstance(a, str) else ""]
        for h, det, s, b, p, c, a in zip(keep["h3"], keep["settlement_detail"], keep["urbanity_score"], keep["bldg_n"],
                                         keep["pop"], keep["core_services_within_5km"], area)
    ]
    pop = d.groupby("settlement")["pop"].sum()
    tot = pop.sum()
    stats = (f"People: urban {pop.get('urban', 0) / tot:.0%}, peri-urban {pop.get('peri_urban', 0) / tot:.0%}, "
             f"rural {pop.get('rural', 0) / tot:.0%}.")
    html = (TEMPLATE.replace("__DATA__", json.dumps(rows, separators=(",", ":")))
            .replace("__DETAIL__", json.dumps(DETAIL)).replace("__COLORS__", json.dumps(COLORS))
            .replace("__LABELS__", json.dumps(LABELS)).replace("__STATS__", stats))
    out = C.MAPS / "kenya_settlement_h3r7.html"
    out.write_text(html, encoding="utf-8")
    print(f"  map: {out} ({out.stat().st_size / 1e6:.1f} MB, {len(rows):,} cells)")
