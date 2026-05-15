"""Batch-add critical minerals watch lists (USGS 2022 list, minus Tungsten which already exists)."""
from __future__ import annotations
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from intel.config import load_config
from intel.cli import _resolve_path
from intel.db import init_db, WatchList
from datetime import datetime

MINERALS = [
    {
        "name": "Lithium",
        "keywords": ["lithium", "lithium carbonate", "lithium hydroxide", "spodumene", "lithium brine", "hard rock lithium", "lithium mining", "battery lithium", "Li-ion", "lithium refinery"],
        "entity_names": ["Chile", "Australia", "Argentina", "China", "SQM", "Albemarle", "Pilbara Minerals", "Ganfeng Lithium"],
        "description": "Critical for EV batteries and grid-scale energy storage.",
        "weight": 1.9,
    },
    {
        "name": "Cobalt",
        "keywords": ["cobalt", "cobalt mining", "cobalt sulfate", "cobalt hydroxide", "cobalt refining", "battery cathode cobalt", "artisanal cobalt", "cobalt supply chain"],
        "entity_names": ["DRC", "Congo", "Glencore", "China Molybdenum", "Freeport Cobalt", "Zambia"],
        "description": "Critical for lithium-ion battery cathodes and aerospace alloys.",
        "weight": 1.8,
    },
    {
        "name": "Nickel",
        "keywords": ["nickel", "nickel sulfate", "nickel laterite", "nickel matte", "battery nickel", "class 1 nickel", "nickel mining", "stainless steel nickel", "HPAL nickel"],
        "entity_names": ["Indonesia", "Philippines", "Russia", "Norilsk Nickel", "Vale", "Glencore", "China"],
        "description": "Critical for EV battery cathodes and stainless steel.",
        "weight": 1.8,
    },
    {
        "name": "Manganese",
        "keywords": ["manganese", "manganese ore", "ferromanganese", "high-purity manganese", "manganese sulfate", "battery manganese", "manganese mining", "HPMSM", "manganese nodules"],
        "entity_names": ["South Africa", "Gabon", "Australia", "China", "Brazil", "South32"],
        "description": "Critical for steel production and next-generation battery cathodes.",
        "weight": 1.5,
    },
    {
        "name": "Graphite",
        "keywords": ["graphite", "natural graphite", "synthetic graphite", "graphite anode", "spherical graphite", "graphite mining", "graphite processing", "anode material", "graphite purification"],
        "entity_names": ["China", "Mozambique", "Madagascar", "Syrah Resources", "NextSource"],
        "description": "Critical for lithium-ion battery anodes.",
        "weight": 1.7,
    },
    {
        "name": "Rare Earth Elements",
        "keywords": ["rare earth", "REE", "neodymium", "dysprosium", "praseodymium", "lanthanum", "cerium", "terbium", "yttrium", "rare earth magnet", "NdFeB magnet", "rare earth processing", "rare earth mining", "Mountain Pass", "Lynas"],
        "entity_names": ["China", "USA", "Australia", "Myanmar", "Lynas Rare Earths", "MP Materials", "Shenghe Resources"],
        "description": "Critical for permanent magnets in EVs, wind turbines, and defense.",
        "weight": 1.9,
    },
    {
        "name": "Platinum Group Metals",
        "keywords": ["platinum", "palladium", "rhodium", "ruthenium", "iridium", "osmium", "PGM", "catalytic converter", "platinum mining", "palladium supply", "fuel cell platinum", "autocatalyst"],
        "entity_names": ["South Africa", "Russia", "Zimbabwe", "Anglo American Platinum", "Norilsk Nickel", "Sibanye-Stillwater"],
        "description": "Critical for autocatalysts, fuel cells, and industrial catalysis.",
        "weight": 1.7,
    },
    {
        "name": "Titanium",
        "keywords": ["titanium", "titanium sponge", "titanium dioxide", "TiO2", "ilmenite", "rutile", "titanium metal", "aerospace titanium", "titanium supply"],
        "entity_names": ["China", "Russia", "Ukraine", "Japan", "VSMPO-AVISMA", "Iluka Resources"],
        "description": "Critical for aerospace, defense, and pigment industries.",
        "weight": 1.5,
    },
    {
        "name": "Vanadium",
        "keywords": ["vanadium", "vanadium pentoxide", "ferrovanadium", "vanadium redox battery", "VRFB", "vanadium mining", "vanadium steel", "V2O5"],
        "entity_names": ["China", "Russia", "South Africa", "Brazil", "Largo Resources"],
        "description": "Critical for steel alloys and grid-scale vanadium flow batteries.",
        "weight": 1.4,
    },
    {
        "name": "Chromium",
        "keywords": ["chromium", "chromite", "ferrochrome", "chromium ore", "stainless steel chromium", "chromium supply", "chromium mining"],
        "entity_names": ["South Africa", "Kazakhstan", "India", "Zimbabwe", "Glencore"],
        "description": "Critical for stainless steel and superalloys.",
        "weight": 1.4,
    },
    {
        "name": "Tantalum",
        "keywords": ["tantalum", "tantalite", "coltan", "tantalum capacitor", "tantalum mining", "conflict minerals tantalum", "tantalum supply"],
        "entity_names": ["DRC", "Rwanda", "Australia", "Brazil", "Global Advanced Metals"],
        "description": "Critical for electronic capacitors and superalloys.",
        "weight": 1.4,
    },
    {
        "name": "Niobium",
        "keywords": ["niobium", "columbium", "ferroniobium", "niobium steel", "niobium superconductor", "niobium mining", "CBMM"],
        "entity_names": ["Brazil", "Canada", "CBMM", "Magris Resources"],
        "description": "Critical for high-strength steel and superconducting applications.",
        "weight": 1.3,
    },
    {
        "name": "Gallium",
        "keywords": ["gallium", "gallium arsenide", "gallium nitride", "GaN", "gallium semiconductor", "gallium export controls", "gallium supply", "China gallium ban"],
        "entity_names": ["China", "Russia", "Germany", "Vital Materials", "AXT Inc"],
        "description": "Critical for semiconductors and China has imposed export controls.",
        "weight": 1.8,
    },
    {
        "name": "Germanium",
        "keywords": ["germanium", "germanium semiconductor", "germanium optics", "germanium export controls", "fiber optic germanium", "germanium supply", "China germanium ban"],
        "entity_names": ["China", "Russia", "Belgium", "Umicore", "Yunnan Germanium"],
        "description": "Critical for semiconductors and infrared optics; China export controls imposed.",
        "weight": 1.8,
    },
    {
        "name": "Indium",
        "keywords": ["indium", "indium tin oxide", "ITO", "flat panel display indium", "thin-film solar indium", "CIGS solar", "indium supply", "indium price"],
        "entity_names": ["China", "South Korea", "Japan", "Canada"],
        "description": "Critical for flat panel displays and thin-film photovoltaics.",
        "weight": 1.4,
    },
    {
        "name": "Tellurium",
        "keywords": ["tellurium", "cadmium telluride", "CdTe", "thin-film solar tellurium", "First Solar tellurium", "tellurium supply", "tellurium price"],
        "entity_names": ["China", "Japan", "USA", "First Solar", "5N Plus"],
        "description": "Critical for cadmium telluride solar panels.",
        "weight": 1.4,
    },
    {
        "name": "Scandium",
        "keywords": ["scandium", "scandium oxide", "scandium aluminum alloy", "solid oxide fuel cell scandium", "SOFC scandium", "scandium supply", "scandium mining"],
        "entity_names": ["China", "Philippines", "Kazakhstan", "Clean TeQ"],
        "description": "Critical for aluminum alloys in aerospace and solid oxide fuel cells.",
        "weight": 1.2,
    },
    {
        "name": "Antimony",
        "keywords": ["antimony", "antimony trioxide", "antimony supply", "flame retardant antimony", "China antimony", "antimony mining", "antimony export controls"],
        "entity_names": ["China", "Russia", "Tajikistan", "Bolivia"],
        "description": "Critical for flame retardants, lead-acid batteries, and military applications.",
        "weight": 1.5,
    },
    {
        "name": "Bismuth",
        "keywords": ["bismuth", "bismuth supply", "bismuth pharmaceuticals", "bismuth production", "bismuth price", "China bismuth"],
        "entity_names": ["China", "Peru", "Mexico"],
        "description": "Critical for pharmaceuticals, fusible alloys, and lead replacement.",
        "weight": 1.1,
    },
    {
        "name": "Beryllium",
        "keywords": ["beryllium", "beryllium copper", "aerospace beryllium", "defense beryllium", "beryllia", "beryllium supply", "beryllium toxicity"],
        "entity_names": ["USA", "Kazakhstan", "Materion", "IBC Advanced Alloys"],
        "description": "Critical for aerospace, defense, and nuclear applications.",
        "weight": 1.5,
    },
    {
        "name": "Zinc",
        "keywords": ["zinc", "zinc mining", "zinc concentrate", "zinc smelting", "galvanizing zinc", "zinc supply", "zinc price", "zinc refinery"],
        "entity_names": ["China", "Australia", "Peru", "India", "Glencore", "Vedanta"],
        "description": "Critical for galvanizing steel and emerging battery technologies.",
        "weight": 1.3,
    },
    {
        "name": "Tin",
        "keywords": ["tin", "tin mining", "tin supply", "tin solder", "tin ore", "cassiterite", "tin price", "electronics tin", "conflict tin"],
        "entity_names": ["China", "Indonesia", "Myanmar", "Peru", "PT Timah", "Minsur"],
        "description": "Critical for electronics solder and specialty alloys.",
        "weight": 1.4,
    },
    {
        "name": "Magnesium",
        "keywords": ["magnesium", "magnesium alloy", "magnesium supply", "magnesium production", "China magnesium", "lightweight metals magnesium", "magnesium price"],
        "entity_names": ["China", "Russia", "Israel", "USA", "Magnola"],
        "description": "Critical for lightweight alloys in automotive and aerospace.",
        "weight": 1.5,
    },
    {
        "name": "Fluorspar",
        "keywords": ["fluorspar", "fluorite", "hydrogen fluoride", "HF", "fluorochemicals", "fluorspar supply", "fluorspar mining", "fluorite mine"],
        "entity_names": ["China", "Mexico", "South Africa", "Mongolia"],
        "description": "Critical for producing hydrogen fluoride used in semiconductor etching.",
        "weight": 1.4,
    },
    {
        "name": "Hafnium",
        "keywords": ["hafnium", "hafnium oxide", "semiconductor hafnium", "gate dielectric hafnium", "chip manufacturing hafnium", "hafnium supply", "zirconium hafnium"],
        "entity_names": ["France", "Germany", "USA", "Areva", "ATI"],
        "description": "Critical for advanced semiconductor chips and nuclear reactor control rods.",
        "weight": 1.5,
    },
    {
        "name": "Zirconium",
        "keywords": ["zirconium", "zirconia", "zirconium sponge", "nuclear zirconium", "zircon sand", "zirconium supply", "zircaloy"],
        "entity_names": ["Australia", "South Africa", "Russia", "Iluka Resources", "ATI"],
        "description": "Critical for nuclear fuel cladding and advanced ceramics.",
        "weight": 1.3,
    },
    {
        "name": "Uranium",
        "keywords": ["uranium", "uranium mining", "uranium enrichment", "nuclear fuel", "yellow cake", "uranium supply", "uranium price", "Kazakhstan uranium", "Cameco"],
        "entity_names": ["Kazakhstan", "Canada", "Australia", "Russia", "Niger", "Cameco", "Kazatomprom", "Rosatom"],
        "description": "Critical for nuclear power generation and weapons programs.",
        "weight": 1.7,
    },
    {
        "name": "Barite",
        "keywords": ["barite", "baryte", "barite supply", "oil drilling barite", "barite mining", "drilling fluid barite", "barite price"],
        "entity_names": ["China", "India", "Morocco", "USA"],
        "description": "Critical for oil and gas drilling fluids.",
        "weight": 1.1,
    },
    {
        "name": "Bauxite",
        "keywords": ["bauxite", "alumina", "aluminum production", "bauxite mining", "bauxite supply", "Guinea bauxite", "bauxite refinery", "Bayer process"],
        "entity_names": ["Guinea", "Australia", "Brazil", "China", "Rio Tinto", "Alcoa", "Rusal"],
        "description": "Critical ore for aluminum production underpinning aerospace and automotive.",
        "weight": 1.4,
    },
    {
        "name": "Silicon",
        "keywords": ["polysilicon", "silicon wafer", "high-purity silicon", "solar silicon", "semiconductor silicon", "silicon supply", "silicon production", "metallurgical silicon"],
        "entity_names": ["China", "Norway", "USA", "Wacker Chemie", "Hemlock Semiconductor", "GCL-Poly"],
        "description": "Critical for semiconductors and photovoltaic solar panels.",
        "weight": 1.6,
    },
    {
        "name": "Copper",
        "keywords": ["copper", "copper mining", "copper supply", "copper concentrate", "copper smelting", "electrification copper", "copper price", "copper strike", "copper deficit"],
        "entity_names": ["Chile", "Peru", "DRC", "China", "Codelco", "Freeport-McMoRan", "Glencore", "BHP"],
        "description": "Critical for electrification infrastructure, EVs, and renewable energy.",
        "weight": 1.6,
    },
    {
        "name": "Arsenic",
        "keywords": ["arsenic", "arsenic trioxide", "gallium arsenide semiconductor", "arsenic supply", "arsenic production", "China arsenic"],
        "entity_names": ["China", "Morocco", "Bolivia"],
        "description": "Critical for compound semiconductors and wood preservatives.",
        "weight": 1.1,
    },
    {
        "name": "Cesium",
        "keywords": ["cesium", "caesium", "cesium atomic clock", "cesium formate", "drilling cesium", "cesium supply", "pollucite"],
        "entity_names": ["Canada", "Zimbabwe", "Sinomine"],
        "description": "Critical for atomic clocks, navigation systems, and oil drilling fluids.",
        "weight": 1.2,
    },
    {
        "name": "Rubidium",
        "keywords": ["rubidium", "rubidium supply", "rubidium atomic clock", "rubidium electronics", "pollucite rubidium"],
        "entity_names": ["China", "Canada", "Sinomine"],
        "description": "Critical for atomic clocks and specialized electronics.",
        "weight": 1.1,
    },
]


def main():
    config = load_config()
    db_path = config.get("db_path", "data/intel.db")
    p = __import__("pathlib").Path(db_path)
    if not p.is_absolute():
        from intel import config as cfg_mod
        p = cfg_mod.PROJECT_ROOT / p
    init_db(str(p))

    added = 0
    skipped = 0

    for m in MINERALS:
        name = m["name"]
        if WatchList.select().where(WatchList.name == name).exists():
            print(f"  [skip] '{name}' already exists")
            skipped += 1
            continue

        WatchList.create(
            name=name,
            description=m.get("description"),
            keywords=json.dumps(m["keywords"]),
            entity_names=json.dumps(m["entity_names"]),
            weight=m.get("weight", 1.0),
            created_at=datetime.utcnow(),
        )
        print(f"  [added] {name}")
        added += 1

    print(f"\nDone. Added {added}, skipped {skipped} (already existed).")
    print(f"Total critical minerals watch lists (excl. Tungsten): {added + skipped}")


if __name__ == "__main__":
    main()
