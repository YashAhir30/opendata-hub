"""
Real-Time Search Aggregator
Searches across verified public data sources in parallel and returns unified results.
"""
import asyncio
import time
import re
from typing import List, Dict, Any, Optional, Tuple
from urllib.parse import quote
import httpx


_STOPWORDS = {
    "a", "an", "and", "any", "about", "available", "by", "collect", "data",
    "dataset", "datasets", "download", "fetch", "find", "for", "from", "get",
    "give", "in", "ingest", "is", "look", "me", "of", "on", "online", "or",
    "please", "public", "resource", "resources", "search", "show", "source",
    "sources", "statistics", "table", "the", "to", "what", "where", "which", "with",
}


def _extract_topic_terms(query: str) -> List[str]:
    """Extract meaningful search terms from a natural-language data request."""
    words = re.findall(r"[a-zA-Z0-9]+", (query or "").lower())
    terms = [w for w in words if w not in _STOPWORDS and len(w) >= 2]
    return terms or words


class SearchResult:
    """Represents a single search result from a data source."""
    def __init__(self, source_name: str, source_type: str, dataset_name: str,
                 description: str, indicator: str = "", record_count: int = 0,
                 requires_key: bool = False):
        self.source_name = source_name
        self.source_type = source_type
        self.dataset_name = dataset_name
        self.description = description
        self.indicator = indicator
        self.record_count = record_count
        self.requires_key = requires_key

    def to_ingest_tag(self) -> str:
        """Convert to the [INGEST_OPTION:...] tag format for frontend rendering."""
        return (
            f"[INGEST_OPTION:source_type={self.source_type}"
            f"&dataset_name={self.dataset_name}"
            f"&indicator={self.indicator}"
            f"&description={self.description[:100]}"
            f"&requires_key={self.requires_key}]"
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_name": self.source_name,
            "source_type": self.source_type,
            "dataset_name": self.dataset_name,
            "description": self.description,
            "indicator": self.indicator,
            "record_count": self.record_count,
            "requires_key": self.requires_key,
        }


class SearchAggregator:
    """Searches across verified public data sources in parallel."""

    TIMEOUT = 8.0
    _wb_cache: Tuple[float, List[Dict[str, Any]]] = (0.0, [])
    _uci_cache: Tuple[float, List[Dict[str, Any]]] = (0.0, [])
    _CACHE_TTL = 3600.0

    @classmethod
    async def search(cls, query: str, user_has_keys: Optional[Dict[str, bool]] = None) -> List[SearchResult]:
        """
        Search verified public sources in parallel for real, importable datasets.
        Returns a ranked list of SearchResult objects.
        """
        if user_has_keys is None:
            user_has_keys = {}

        tasks = [
            cls._search_world_bank(query),
            cls._search_who(query),
            cls._search_uci_ml(query),
            cls._search_huggingface(query),
            cls._search_wikipedia(query),
            cls._search_datagov_in(query),
            cls._search_nasa(query),
        ]

        all_results = await asyncio.gather(*tasks, return_exceptions=True)

        combined: List[SearchResult] = []
        seen_keys = set()
        for result in all_results:
            if isinstance(result, list):
                for item in result:
                    dedup_key = (item.source_type, item.indicator or item.dataset_name)
                    if dedup_key not in seen_keys:
                        seen_keys.add(dedup_key)
                        combined.append(item)
            elif isinstance(result, Exception):
                print(f"Search source error: {result}")

        terms = _extract_topic_terms(query)
        query_lower = (query or "").lower()

        def relevance_score(r: SearchResult) -> int:
            name_l = r.dataset_name.lower()
            desc_l = (r.description or "").lower()
            score = 0
            if query_lower and query_lower in name_l:
                score += 15
            if query_lower and query_lower in desc_l:
                score += 8
            for term in terms:
                if term in name_l:
                    score += 6
                elif term in desc_l:
                    score += 3
            if not r.requires_key:
                score += 4  # Prefer free, no-key sources
            return -score

        combined.sort(key=relevance_score)
        return combined[:10]

    # Common country names -> World Bank ISO3 codes (for country-specific imports)
    COUNTRY_ISO3 = {
        "india": "IND", "china": "CHN", "united states": "USA", "usa": "USA", "us": "USA",
        "nigeria": "NGA", "brazil": "BRA", "japan": "JPN", "germany": "DEU", "france": "FRA",
        "united kingdom": "GBR", "uk": "GBR", "britain": "GBR", "italy": "ITA", "canada": "CAN",
        "russia": "RUS", "indonesia": "IDN", "pakistan": "PAK", "bangladesh": "BGD",
        "mexico": "MEX", "cambodia": "KHM", "vietnam": "VNM", "thailand": "THA",
        "philippines": "PHL", "south africa": "ZAF", "egypt": "EGY", "kenya": "KEN",
        "ethiopia": "ETH", "ghana": "GHA", "tanzania": "TZA", "argentina": "ARG",
        "colombia": "COL", "chile": "CHL", "peru": "PER", "spain": "ESP", "turkey": "TUR",
        "iran": "IRN", "iraq": "IRQ", "saudi arabia": "SAU", "south korea": "KOR",
        "korea": "KOR", "australia": "AUS", "new zealand": "NZL", "netherlands": "NLD",
        "sweden": "SWE", "norway": "NOR", "poland": "POL", "ukraine": "UKR", "nepal": "NPL",
        "sri lanka": "LKA", "myanmar": "MMR", "malaysia": "MYS", "singapore": "SGP",
        "uae": "ARE", "united arab emirates": "ARE", "qatar": "QAT", "israel": "ISR",
        "morocco": "MAR", "algeria": "DZA", "sudan": "SDN", "uganda": "UGA", "angola": "AGO",
    }

    @classmethod
    def _detect_country(cls, q: str):
        """Return (DisplayName, ISO3) if a known country is named, longest match first."""
        best = None
        for name, iso in cls.COUNTRY_ISO3.items():
            if re.search(r'\b' + re.escape(name) + r'\b', q) and (best is None or len(name) > len(best[0])):
                best = (name, iso)
        return (best[0].title(), best[1]) if best else None

    @classmethod
    async def _get_wb_catalog(cls) -> List[Dict[str, Any]]:
        now = time.time()
        if cls._wb_cache[1] and (now - cls._wb_cache[0]) < cls._CACHE_TTL:
            return cls._wb_cache[1]
        try:
            async with httpx.AsyncClient(timeout=cls.TIMEOUT, follow_redirects=True) as client:
                res = await client.get("https://api.worldbank.org/v2/indicator?format=json&per_page=1500&source=2")
                if res.status_code == 200:
                    data = res.json()
                    if isinstance(data, list) and len(data) >= 2 and isinstance(data[1], list):
                        cls._wb_cache = (now, data[1])
                        return data[1]
        except Exception as e:
            print(f"World Bank catalog fetch error: {e}")
        return cls._wb_cache[1]

    @classmethod
    async def _search_world_bank(cls, query: str) -> List[SearchResult]:
        """Search World Bank curated indicators + live WDI catalog."""
        results: List[SearchResult] = []
        country = cls._detect_country(query.lower())
        indicator_map = {
            "population": ("SP.POP.TOTL", "Total Population"),
            "gdp": ("NY.GDP.MKTP.CD", "GDP (Current USD)"),
            "gdp per capita": ("NY.GDP.PCAP.CD", "GDP per Capita (Current USD)"),
            "life expectancy": ("SP.DYN.LE00.IN", "Life Expectancy at Birth"),
            "literacy": ("SE.ADT.LITR.ZS", "Literacy Rate (% Adults 15+)"),
            "unemployment": ("SL.UEM.TOTL.ZS", "Unemployment Rate (% of labor force)"),
            "inflation": ("FP.CPI.TOTL.ZG", "Inflation (Consumer Prices, Annual %)"),
            "poverty": ("SI.POV.DDAY", "Poverty headcount ratio at $2.15/day"),
            "co2": ("EN.ATM.CO2E.KT", "CO2 Emissions (kt)"),
            "carbon": ("EN.ATM.CO2E.KT", "CO2 Emissions (kt)"),
            "education": ("SE.PRM.ENRR", "Primary School Enrollment (% gross)"),
            "health": ("SH.XPD.CHEX.GD.ZS", "Health Expenditure (% of GDP)"),
            "trade": ("NE.TRD.GNFS.ZS", "Trade (% of GDP)"),
            "exports": ("NE.EXP.GNFS.ZS", "Exports of Goods & Services (% of GDP)"),
            "imports": ("NE.IMP.GNFS.ZS", "Imports of Goods & Services (% of GDP)"),
            "forest": ("AG.LND.FRST.ZS", "Forest Area (% of land)"),
            "water": ("SH.H2O.SMDW.ZS", "Access to Safe Drinking Water (%)"),
            "electricity": ("EG.ELC.ACCS.ZS", "Access to Electricity (% of population)"),
            "renewable": ("EG.FEC.RNEW.ZS", "Renewable Energy Consumption (%)"),
            "energy": ("EG.USE.PCAP.KG.OE", "Energy Use (kg of oil equivalent per capita)"),
            "internet": ("IT.NET.USER.ZS", "Internet Users (% of population)"),
            "mobile": ("IT.CEL.SETS.P2", "Mobile Subscriptions (per 100 people)"),
            "birth rate": ("SP.DYN.CBRT.IN", "Birth Rate (per 1,000 people)"),
            "death rate": ("SP.DYN.CDRT.IN", "Death Rate (per 1,000 people)"),
            "fertility": ("SP.DYN.TFRT.IN", "Fertility Rate (births per woman)"),
            "agriculture": ("NV.AGR.TOTL.ZS", "Agriculture, Forestry, and Fishing (% of GDP)"),
            "urban": ("SP.URB.TOTL.IN.ZS", "Urban Population (% of total)"),
            "tourism": ("ST.INT.ARVL", "International Tourism Arrivals"),
        }

        q = query.lower()
        seen_codes = set()
        for keyword, (code, name) in indicator_map.items():
            if keyword in q and code not in seen_codes:
                seen_codes.add(code)
                if country:
                    cname, iso = country
                    results.append(SearchResult(
                        source_name="World Bank", source_type="WORLD_BANK",
                        dataset_name=f"World Bank - {cname}: {name}",
                        description=f"{name} for {cname} ({code}), annual 1960-2023, from the World Bank.",
                        indicator=f"{code}@{iso}", record_count=64, requires_key=False))
                else:
                    results.append(SearchResult(
                        source_name="World Bank", source_type="WORLD_BANK",
                        dataset_name=f"World Bank - {name}",
                        description=f"World Bank indicator: {name} ({code}) for 200+ countries (2000-2023).",
                        indicator=code, record_count=1000, requires_key=False))

        # Dynamic WDI catalog search when curated terms don't cover the topic
        if not results:
            country_words = set((country[0].lower().split()) if country else [])
            topic_terms = [t for t in _extract_topic_terms(query) if t not in country_words]
            if topic_terms:
                catalog = await cls._get_wb_catalog()
                scored = []
                for ind in catalog:
                    ind_id = ind.get("id", "")
                    ind_name = ind.get("name", "")
                    if not ind_id or not ind_name or ind_id in seen_codes:
                        continue
                    name_l = ind_name.lower()
                    hits = sum(1 for t in topic_terms if re.search(r'\b' + re.escape(t), name_l))
                    if hits > 0 and (len(topic_terms) == 1 or hits >= min(2, len(topic_terms))):
                        scored.append((hits, -len(ind_name), ind_id, ind_name, ind.get("sourceNote", "")))
                scored.sort(reverse=True)
                for _, _, ind_id, ind_name, note in scored[:3]:
                    seen_codes.add(ind_id)
                    if country:
                        cname, iso = country
                        results.append(SearchResult(
                            source_name="World Bank", source_type="WORLD_BANK",
                            dataset_name=f"World Bank - {cname}: {ind_name[:70]}",
                            description=(note or f"{ind_name} for {cname} ({ind_id})")[:180],
                            indicator=f"{ind_id}@{iso}", record_count=64, requires_key=False))
                    else:
                        results.append(SearchResult(
                            source_name="World Bank", source_type="WORLD_BANK",
                            dataset_name=f"World Bank - {ind_name[:70]}",
                            description=(note or f"World Bank WDI indicator {ind_id}")[:180],
                            indicator=ind_id, record_count=1000, requires_key=False))
        return results

    @classmethod
    async def _search_who(cls, query: str) -> List[SearchResult]:
        """Search WHO GHO curated + live OData indicators."""
        results: List[SearchResult] = []
        who_map = {
            "life expectancy": ("WHOSIS_000001", "Life Expectancy at Birth"),
            "mortality": ("MDG_0000000001", "Under-5 Mortality Rate"),
            "malaria": ("MALARIA_CONF_CASES", "Confirmed Malaria Cases"),
            "tuberculosis": ("MDG_0000000020", "TB Incidence per 100,000"),
            "hiv": ("HIV_0000000001", "People Living with HIV"),
            "vaccination": ("WHS4_100", "Measles Immunization Coverage (%)"),
            "immunization": ("WHS4_100", "Measles Immunization Coverage (%)"),
            "obesity": ("NCD_BMI_30A", "Prevalence of Obesity Among Adults"),
            "diabetes": ("NCD_GLUC_04", "Raised Blood Glucose"),
            "alcohol": ("SA_0000001462", "Alcohol Consumption per Capita"),
            "smoking": ("M_Est_smk_curr_std", "Tobacco Smoking Prevalence"),
            "sanitation": ("WSH_SANITATION_SAFELY_MANAGED", "Safely Managed Sanitation"),
            "suicide": ("SDGSUICIDE", "Suicide Mortality Rate"),
        }

        q = query.lower()
        seen = set()
        for keyword, (code, name) in who_map.items():
            if keyword in q and code not in seen:
                seen.add(code)
                results.append(SearchResult(
                    source_name="WHO",
                    source_type="WHO",
                    dataset_name=f"WHO - {name}",
                    description=f"World Health Organization indicator: {name} ({code}) across WHO member states.",
                    indicator=code,
                    record_count=500,
                    requires_key=False,
                ))

        # Live WHO OData Indicator search for any health topic
        if not results:
            terms = _extract_topic_terms(query)
            for term in terms[:2]:
                if len(term) < 4:
                    continue
                try:
                    safe_term = term.replace("'", "''")
                    url = f"https://ghoapi.azureedge.net/api/Indicator?$top=3&$filter=contains(tolower(IndicatorName),'{safe_term}')"
                    async with httpx.AsyncClient(timeout=cls.TIMEOUT, follow_redirects=True) as client:
                        res = await client.get(url)
                        if res.status_code == 200:
                            for item in res.json().get("value", [])[:3]:
                                code = item.get("IndicatorCode")
                                name = item.get("IndicatorName")
                                if code and name and code not in seen:
                                    seen.add(code)
                                    results.append(SearchResult(
                                        source_name="WHO",
                                        source_type="WHO",
                                        dataset_name=f"WHO - {name[:75]}",
                                        description=f"World Health Organization GHO indicator ({code}).",
                                        indicator=code,
                                        record_count=500,
                                        requires_key=False,
                                    ))
                except Exception as e:
                    print(f"WHO search error: {e}")

        return results[:3]

    @classmethod
    async def _get_uci_catalog(cls) -> List[Dict[str, Any]]:
        now = time.time()
        if cls._uci_cache[1] and (now - cls._uci_cache[0]) < cls._CACHE_TTL:
            return cls._uci_cache[1]
        try:
            async with httpx.AsyncClient(timeout=cls.TIMEOUT, follow_redirects=True) as client:
                res = await client.get("https://archive.ics.uci.edu/api/datasets/list")
                if res.status_code == 200:
                    items = res.json().get("data", [])
                    if isinstance(items, list):
                        cls._uci_cache = (now, items)
                        return items
        except Exception as e:
            print(f"UCI catalog fetch error: {e}")
        return cls._uci_cache[1]

    @classmethod
    async def _search_uci_ml(cls, query: str) -> List[SearchResult]:
        """Search UCI ML Repository datasets (curated + live list)."""
        results: List[SearchResult] = []
        uci_datasets = {
            "iris": (53, "Iris", "Classic iris flower classification dataset with 150 samples and 4 features."),
            "heart": (45, "Heart Disease", "Heart disease diagnostic dataset with 303 instances and 14 attributes."),
            "wine": (109, "Wine", "Wine recognition data from chemical analysis of wines grown in Italy."),
            "breast cancer": (17, "Breast Cancer Wisconsin", "Breast cancer diagnostic dataset with 569 instances."),
            "car": (19, "Car Evaluation", "Car evaluation dataset derived from a hierarchical decision model."),
            "mushroom": (73, "Mushroom", "Mushroom classification dataset — edible vs poisonous."),
            "adult": (2, "Adult Income", "Census income dataset for predicting whether income exceeds $50K/yr."),
            "student": (320, "Student Performance", "Student achievement in secondary education."),
            "abalone": (1, "Abalone", "Predicting the age of abalone from physical measurements."),
        }

        q = query.lower()
        seen_ids = set()
        for keyword, (dataset_id, name, desc) in uci_datasets.items():
            if re.search(r'\b' + re.escape(keyword) + r'\b', q) and dataset_id not in seen_ids:
                seen_ids.add(dataset_id)
                results.append(SearchResult(
                    source_name="UCI ML Repository",
                    source_type="UCI_ML",
                    dataset_name=f"UCI - {name}",
                    description=desc,
                    indicator=str(dataset_id),
                    record_count=200,
                    requires_key=False,
                ))

        if not results:
            terms = _extract_topic_terms(query)
            if terms:
                catalog = await cls._get_uci_catalog()
                for item in catalog:
                    ds_id = item.get("id")
                    name = item.get("name", "")
                    if not ds_id or not name or ds_id in seen_ids:
                        continue
                    name_l = name.lower()
                    if any(re.search(r'\b' + re.escape(t) + r'\b', name_l) for t in terms):
                        seen_ids.add(ds_id)
                        results.append(SearchResult(
                            source_name="UCI ML Repository",
                            source_type="UCI_ML",
                            dataset_name=f"UCI - {name}",
                            description=f"UCI Machine Learning Repository dataset #{ds_id}: {name}.",
                            indicator=str(ds_id),
                            record_count=200,
                            requires_key=False,
                        ))
                        if len(results) >= 3:
                            break
        return results

    @classmethod
    async def _search_huggingface(cls, query: str) -> List[SearchResult]:
        """Search Hugging Face datasets hub and keep only datasets with readable viewer rows."""
        terms = _extract_topic_terms(query)
        search_q = " ".join(terms[:4]) if terms else query
        if not search_q.strip():
            return []
        results: List[SearchResult] = []
        try:
            async with httpx.AsyncClient(timeout=cls.TIMEOUT, follow_redirects=True) as client:
                res = await client.get(
                    f"https://huggingface.co/api/datasets?search={quote(search_q)}&limit=5&sort=downloads"
                )
                if res.status_code != 200:
                    return []
                candidates = [ds for ds in res.json()[:5] if ds.get("id") and not ds.get("gated")]

                async def check_splits(ds):
                    ds_id = ds["id"]
                    try:
                        sp = await client.get(
                            f"https://datasets-server.huggingface.co/splits?dataset={quote(ds_id, safe='')}",
                            timeout=4.0,
                        )
                        if sp.status_code == 200 and sp.json().get("splits"):
                            return ds
                    except Exception:
                        pass
                    return None

                verified = await asyncio.gather(*(check_splits(ds) for ds in candidates))
                for ds in verified:
                    if not ds:
                        continue
                    ds_id = ds["id"]
                    desc = (ds.get("description") or "").strip().replace("\n", " ")
                    results.append(SearchResult(
                        source_name="Hugging Face",
                        source_type="HUGGING_FACE",
                        dataset_name=f"HuggingFace - {ds_id[:55]}",
                        description=(desc[:180] or f"Hugging Face public dataset ({ds_id})."),
                        indicator=ds_id,
                        record_count=ds.get("downloads", 0),
                        requires_key=False,
                    ))
                    if len(results) >= 3:
                        break
        except Exception as e:
            print(f"HuggingFace search error: {e}")

        return results

    @classmethod
    async def _search_wikipedia(cls, query: str) -> List[SearchResult]:
        """Search Wikipedia for articles likely containing structured data tables."""
        terms = _extract_topic_terms(query)
        if not terms:
            return []
        search_q = " ".join(terms[:5])
        results: List[SearchResult] = []
        try:
            async with httpx.AsyncClient(
                timeout=cls.TIMEOUT,
                follow_redirects=True,
                headers={"User-Agent": "OpenDataHub/1.0 (contact: admin@opendatahub.ai)"},
            ) as client:
                res = await client.get(
                    "https://en.wikipedia.org/w/api.php",
                    params={
                        "action": "query",
                        "list": "search",
                        "srsearch": search_q,
                        "format": "json",
                        "srlimit": 4,
                    },
                )
                if res.status_code == 200:
                    hits = res.json().get("query", {}).get("search", [])
                    # Prefer "List of ..." pages which contain rich data tables
                    hits.sort(key=lambda h: (0 if h.get("title", "").lower().startswith("list of") else 1))
                    for h in hits[:2]:
                        title = h.get("title", "")
                        if not title:
                            continue
                        snippet = re.sub(r"<[^>]+>", "", h.get("snippet", ""))
                        results.append(SearchResult(
                            source_name="Wikipedia",
                            source_type="WIKIMEDIA",
                            dataset_name=f"Wikipedia - {title[:65]}",
                            description=(snippet or f"Tabular data extracted from Wikipedia: {title}")[:180],
                            indicator=title,
                            record_count=50,
                            requires_key=False,
                        ))
        except Exception as e:
            print(f"Wikipedia search error: {e}")
        return results

    @classmethod
    async def _search_datagov_in(cls, query: str) -> List[SearchResult]:
        """Search India Data.gov.in curated real resources."""
        q = query.lower()
        catalog = [
            ("9ef84268-d588-465a-a308-a864a43d0070",
             "Daily Commodity / Mandi Prices",
             "Current daily price of various commodities from markets (mandis) across India.",
             ["price", "mandi", "commodity", "commodities", "crop", "vegetable", "market", "food", "agri", "agriculture"]),
            ("3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69",
             "Real-time Air Quality Index (AQI)",
             "Real-time Air Quality Index from monitoring stations across India.",
             ["air", "quality", "aqi", "pollution", "pollutant", "environment", "smog"]),
        ]
        out = []
        for rid, name, desc, kws in catalog:
            if any(k in q for k in kws):
                out.append(SearchResult(
                    source_name="Data.gov.in", source_type="DATA_GOV_IN",
                    dataset_name=f"Data.gov.in - {name}", description=desc,
                    indicator=rid, record_count=0, requires_key=True,
                ))
        return out

    @classmethod
    async def _search_nasa(cls, query: str) -> List[SearchResult]:
        """Search NASA open data APIs."""
        results = []
        nasa_map = {
            "asteroid": ("neo", "Near-Earth Objects (Asteroids)", "Track near-Earth asteroids with orbit data, size estimates, and close approach info."),
            "near-earth": ("neo", "Near-Earth Objects (Asteroids)", "Track near-Earth asteroids with orbit data and close approach info."),
            "astronomy": ("apod", "Astronomy Picture of the Day", "Curated daily astronomy records and descriptions from NASA APOD."),
            "apod": ("apod", "Astronomy Picture of the Day", "Curated daily astronomy records and descriptions from NASA APOD."),
        }

        q = query.lower()
        seen = set()
        for keyword, (endpoint, name, desc) in nasa_map.items():
            if keyword in q and endpoint not in seen:
                seen.add(endpoint)
                results.append(SearchResult(
                    source_name="NASA",
                    source_type="NASA",
                    dataset_name=f"NASA - {name}",
                    description=desc,
                    indicator=endpoint,
                    record_count=30,
                    requires_key=True,
                ))
        return results
