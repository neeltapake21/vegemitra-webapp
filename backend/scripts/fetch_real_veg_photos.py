"""Download genuine real vegetable photographs for all 43 VegMitra catalogue items into frontend/public/vegetables/*.jpg."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Dict, Optional

import httpx

ROOT = Path(__file__).resolve().parent.parent.parent
OUT_DIR = ROOT / "frontend" / "public" / "vegetables"
OUT_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = ROOT / "backend" / "vegmitra.db"

HEADERS = {
    "User-Agent": "VegMitraMarketplace/1.0 (https://github.com/vegmitra; engineering@vegmitra.local) httpx/0.27"
}

SLUG_TO_WIKI_TITLES: Dict[str, list[str]] = {
    "everyday-curry-cut": ["Mirepoix", "Vegetable_curry", "Curry"],
    "stir-fry-mix": ["Stir_frying", "Chop_suey", "Julienne_(cooking)"],
    "sambar-ready-pack": ["Sambar_(dish)", "Drumstick_(vegetable)"],
    "palak-paneer-prep-pack": ["Palak_paneer", "Spinach"],
    "palak-spinach": ["Spinach", "Baby_spinach"],
    "methi-fenugreek": ["Fenugreek"],
    "shepu-dill": ["Dill"],
    "coriander-leaves": ["Coriander", "Cilantro"],
    "mint-pudina": ["Mentha", "Peppermint"],
    "amaranth-chaulai": ["Amaranthus_tricolor", "Amaranth"],
    "bathua": ["Chenopodium_album"],
    "curry-leaves": ["Curry_tree"],
    "spring-onion-greens": ["Scallion"],
    "drumstick-leaves": ["Moringa_oleifera"],
    "mustard-greens-sarson": ["Brassica_juncea", "Mustard_greens"],
    "lettuce": ["Lettuce"],
    "potato-aloo": ["Potato"],
    "tomato": ["Tomato"],
    "onion": ["Onion"],
    "red-onion": ["Red_onion"],
    "green-chilli": ["Chili_pepper", "Serrano_pepper"],
    "capsicum": ["Bell_pepper"],
    "carrot": ["Carrot"],
    "beetroot": ["Beetroot"],
    "cabbage": ["Cabbage"],
    "cauliflower": ["Cauliflower"],
    "brinjal-baingan": ["Eggplant"],
    "cucumber": ["Cucumber"],
    "bottle-gourd-lauki": ["Calabash"],
    "bitter-gourd-karela": ["Momordica_charantia"],
    "ridge-gourd-turai": ["Luffa", "Luffa_acutangula"],
    "lady-finger-bhindi": ["Okra"],
    "pumpkin": ["Pumpkin"],
    "radish-mooli": ["Radish", "Daikon"],
    "french-beans": ["Green_bean"],
    "cluster-beans-gawar": ["Guar"],
    "green-peas-matar": ["Pea"],
    "sweet-corn": ["Sweet_corn"],
    "broccoli": ["Broccoli"],
    "mushroom": ["Agaricus_bisporus"],
    "ginger": ["Ginger"],
    "garlic": ["Garlic"],
    "lemon": ["Lemon"],
}

COMMONS_FALLBACK_QUERIES: Dict[str, str] = {
    "everyday-curry-cut": "chopped fresh vegetables onion tomato",
    "stir-fry-mix": "bell pepper carrot broccoli sliced vegetables",
    "sambar-ready-pack": "fresh drumsticks okra vegetables",
    "palak-paneer-prep-pack": "palak paneer spinach",
    "bathua": "Chenopodium album leaves",
    "drumstick-leaves": "Moringa oleifera leaves",
    "mustard-greens-sarson": "mustard greens brassica juncea",
    "cluster-beans-gawar": "Cyamopsis tetragonoloba pods",
    "ridge-gourd-turai": "Luffa acutangula vegetable",
}


def _is_valid_raster(data: bytes) -> bool:
    if len(data) < 4000:
        return False
    return (
        data.startswith(b"\xff\xd8\xff")  # JPEG
        or data.startswith(b"\x89PNG\r\n\x1a\n")  # PNG
        or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")  # WebP
    )


def _fetch_wiki_thumb(client: httpx.Client, title: str) -> Optional[str]:
    url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{title}"
    r = client.get(url, timeout=15)
    if r.status_code != 200:
        return None
    payload = r.json()
    thumb = payload.get("thumbnail", {}).get("source") or payload.get("originalimage", {}).get("source")
    if thumb and not thumb.lower().endswith(".svg"):
        return thumb
    return None


def _fetch_commons_search(client: httpx.Client, query: str) -> Optional[str]:
    params = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrnamespace": "6",
        "gsrsearch": f"{query} filetype:bitmap",
        "gsrlimit": "5",
        "prop": "imageinfo",
        "iiprop": "url|mime",
        "iiurlwidth": "640",
    }
    r = client.get("https://commons.wikimedia.org/w/api.php", params=params, timeout=15)
    if r.status_code != 200:
        return None
    pages = r.json().get("query", {}).get("pages", {})
    for page in pages.values():
        infos = page.get("imageinfo") or []
        if not infos:
            continue
        mime = infos[0].get("mime", "")
        if mime in {"image/jpeg", "image/png", "image/webp"}:
            return infos[0].get("thumburl") or infos[0].get("url")
    return None


def main() -> None:
    downloaded = 0
    failed = []
    with httpx.Client(headers=HEADERS, follow_redirects=True) as client:
        for slug, titles in SLUG_TO_WIKI_TITLES.items():
            dest = OUT_DIR / f"{slug}.jpg"
            img_bytes = None
            src_used = None
            for title in titles:
                try:
                    img_url = _fetch_wiki_thumb(client, title)
                    if img_url:
                        resp = client.get(img_url, timeout=20)
                        if resp.status_code == 200 and _is_valid_raster(resp.content):
                            img_bytes = resp.content
                            src_used = img_url
                            break
                except Exception:
                    pass
                time.sleep(0.15)

            if img_bytes is None:
                q = COMMONS_FALLBACK_QUERIES.get(slug, slug.replace("-", " ") + " vegetable")
                try:
                    img_url = _fetch_commons_search(client, q)
                    if img_url:
                        resp = client.get(img_url, timeout=20)
                        if resp.status_code == 200 and _is_valid_raster(resp.content):
                            img_bytes = resp.content
                            src_used = img_url
                except Exception:
                    pass

            if img_bytes:
                dest.write_bytes(img_bytes)
                downloaded += 1
                print(f"[OK] {slug}: {len(img_bytes)} bytes <- {src_used}")
            else:
                failed.append(slug)
                print(f"[MISS] {slug}")

    # Update live vegmitra.db rows if present
    if DB_PATH.exists():
        con = sqlite3.connect(DB_PATH)
        cur = con.cursor()
        for slug in SLUG_TO_WIKI_TITLES:
            if (OUT_DIR / f"{slug}.jpg").exists():
                cur.execute("UPDATE vegetables SET image_url = ? WHERE slug = ?", (f"/vegetables/{slug}.jpg", slug))
        con.commit()
        con.close()

    print(f"Summary: {downloaded}/{len(SLUG_TO_WIKI_TITLES)} downloaded; failed={failed}")


if __name__ == "__main__":
    main()
