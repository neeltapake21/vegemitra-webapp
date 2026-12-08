from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.seed import VEGETABLE_CATALOGUE

OUT_DIR = ROOT / "frontend" / "public" / "vegetables"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def _shape_svg(slug: str, color: str) -> str:
    if "curry-cut" in slug or "stir-fry" in slug or "sambar-ready" in slug or "palak-paneer" in slug:
        # Ready-to-Cook Combo Bowl / Tray with fresh multi-cut cubes & greens
        return f"""
        <ellipse cx="160" cy="206" rx="84" ry="16" fill="#133224" opacity="0.14"/>
        <rect x="78" y="88" width="164" height="108" rx="22" fill="#133224"/>
        <rect x="86" y="96" width="148" height="92" rx="16" fill="#faf6ea"/>
        <circle cx="122" cy="134" r="24" fill="#22c55e" opacity="0.9"/>
        <circle cx="162" cy="126" r="22" fill="#ef4444" opacity="0.9"/>
        <circle cx="198" cy="136" r="24" fill="#ea580c" opacity="0.9"/>
        <rect x="108" y="152" width="26" height="20" rx="5" fill="#9ae633"/>
        <rect x="148" y="150" width="26" height="22" rx="5" fill="#facc15"/>
        <rect x="186" y="154" width="24" height="18" rx="5" fill="#16a34a"/>
        <path d="M110 112 Q160 72 210 112" stroke="{color}" stroke-width="3" fill="none" opacity="0.5"/>
        <rect x="116" y="64" width="88" height="20" rx="10" fill="#9ae633"/>
        <text x="160" y="78" text-anchor="middle" font-family="sans-serif" font-size="10" font-weight="800" fill="#133224">COMBO PACK</text>
        """
    if "palak" in slug or "methi" in slug or "shepu" in slug or "coriander" in slug or "mint" in slug or "amaranth" in slug or "bathua" in slug or "curry" in slug or "drumstick" in slug or "mustard" in slug or "lettuce" in slug or "spring-onion" in slug:
        # Layered crisp leafy greens bouquet
        return f"""
        <ellipse cx="160" cy="195" rx="78" ry="18" fill="#14532d" opacity="0.12"/>
        <path d="M160 200 C110 175 88 122 118 76 C142 92 156 135 160 200 Z" fill="{color}" opacity="0.88"/>
        <path d="M160 200 C210 175 232 122 202 76 C178 92 164 135 160 200 Z" fill="#16a34a" opacity="0.92"/>
        <path d="M160 205 C128 158 130 92 160 52 C190 92 192 158 160 205 Z" fill="#22c55e"/>
        <path d="M160 66 L160 198 M160 112 L138 96 M160 138 L182 120 M160 162 L135 148" stroke="#dcfce7" stroke-width="3" stroke-linecap="round" opacity="0.75"/>
        <circle cx="132" cy="96" r="4" fill="#ffffff" opacity="0.75"/>
        <circle cx="186" cy="112" r="3.5" fill="#ffffff" opacity="0.7"/>
        """
    if "tomato" in slug:
        return """
        <ellipse cx="160" cy="204" rx="70" ry="16" fill="#7f1d1d" opacity="0.14"/>
        <circle cx="136" cy="142" r="52" fill="#dc2626"/>
        <circle cx="188" cy="150" r="46" fill="#ef4444"/>
        <ellipse cx="122" cy="122" rx="16" ry="10" transform="rotate(-25 122 122)" fill="#fca5a5" opacity="0.45"/>
        <path d="M136 90 C126 78 144 74 146 88 C156 76 164 88 148 94 C156 102 140 106 136 96 C122 104 118 92 136 90 Z" fill="#15803d"/>
        <path d="M188 104 C180 94 194 90 196 102 C204 92 212 102 198 108 Z" fill="#16a34a"/>
        """
    if "potato" in slug or "ginger" in slug or "garlic" in slug:
        return f"""
        <ellipse cx="160" cy="202" rx="76" ry="15" fill="#713f12" opacity="0.14"/>
        <ellipse cx="138" cy="146" rx="54" ry="42" transform="rotate(-12 138 146)" fill="{color}"/>
        <ellipse cx="192" cy="156" rx="44" ry="34" transform="rotate(14 192 156)" fill="#d97706" opacity="0.9"/>
        <circle cx="118" cy="134" r="4" fill="#fef3c7" opacity="0.5"/>
        <circle cx="152" cy="156" r="3.5" fill="#78350f" opacity="0.35"/>
        <circle cx="200" cy="148" r="3" fill="#fef3c7" opacity="0.45"/>
        """
    if "onion" in slug or "beetroot" in slug:
        return f"""
        <ellipse cx="160" cy="204" rx="70" ry="14" fill="#4c0519" opacity="0.14"/>
        <path d="M160 70 C166 90 212 116 212 154 C212 184 188 200 160 200 C132 200 108 184 108 154 C108 116 154 90 160 70 Z" fill="{color}"/>
        <path d="M160 78 C154 114 134 148 142 192 M160 78 C166 114 186 148 178 192" stroke="#ffe4e6" stroke-width="2.5" fill="none" opacity="0.45"/>
        <path d="M155 70 L160 52 L165 70" stroke="#16a34a" stroke-width="4" stroke-linecap="round" fill="none"/>
        """
    if "carrot" in slug or "radish" in slug or "chilli" in slug:
        return f"""
        <ellipse cx="160" cy="206" rx="68" ry="14" fill="#14532d" opacity="0.12"/>
        <path d="M114 96 C126 84 148 86 164 102 L206 184 C210 192 200 198 192 192 L116 130 C104 118 104 104 114 96 Z" fill="{color}"/>
        <path d="M116 96 C100 80 94 64 104 58 M122 92 C116 70 124 56 134 58 M128 96 C138 78 148 72 154 78" stroke="#16a34a" stroke-width="5" stroke-linecap="round" fill="none"/>
        """
    if "peas" in slug or "beans" in slug or "gawar" in slug or "bhindi" in slug:
        return f"""
        <ellipse cx="160" cy="204" rx="74" ry="14" fill="#14532d" opacity="0.12"/>
        <path d="M96 156 C120 96 184 80 226 108 C210 156 154 184 96 156 Z" fill="{color}"/>
        <circle cx="136" cy="142" r="11" fill="#bbf7d0"/>
        <circle cx="162" cy="130" r="11" fill="#bbf7d0"/>
        <circle cx="188" cy="118" r="10" fill="#bbf7d0"/>
        <path d="M108 176 C140 162 190 152 224 166" stroke="#15803d" stroke-width="14" stroke-linecap="round" fill="none" opacity="0.85"/>
        """
    if "cauliflower" in slug or "broccoli" in slug or "cabbage" in slug:
        floret = "#f8fafc" if "cauliflower" in slug else ("#15803d" if "broccoli" in slug else "#84cc16")
        leaf = "#16a34a"
        return f"""
        <ellipse cx="160" cy="204" rx="74" ry="15" fill="#14532d" opacity="0.14"/>
        <path d="M102 152 C92 186 126 202 160 198 C194 202 228 186 218 152 C194 168 126 168 102 152 Z" fill="{leaf}"/>
        <circle cx="132" cy="126" r="30" fill="{floret}" stroke="#cbd5e1" stroke-width="2"/>
        <circle cx="188" cy="128" r="28" fill="{floret}" stroke="#cbd5e1" stroke-width="2"/>
        <circle cx="160" cy="108" r="34" fill="{floret}" stroke="#cbd5e1" stroke-width="2"/>
        <circle cx="160" cy="142" r="30" fill="{floret}"/>
        """
    if "lemon" in slug or "corn" in slug or "pumpkin" in slug:
        return f"""
        <ellipse cx="160" cy="204" rx="72" ry="15" fill="#713f12" opacity="0.14"/>
        <ellipse cx="160" cy="138" rx="64" ry="52" fill="{color}"/>
        <ellipse cx="142" cy="118" rx="18" ry="10" transform="rotate(-22 142 118)" fill="#fef9c3" opacity="0.5"/>
        <path d="M160 86 C166 72 182 68 188 76 C178 86 168 88 160 86 Z" fill="#16a34a"/>
        """
    # Default vibrant gourd/brinjal/capsicum/cucumber
    return f"""
    <ellipse cx="160" cy="204" rx="72" ry="14" fill="#14532d" opacity="0.14"/>
    <rect x="108" y="84" width="104" height="106" rx="44" fill="{color}"/>
    <ellipse cx="138" cy="116" rx="14" ry="24" transform="rotate(-15 138 116)" fill="#ffffff" opacity="0.22"/>
    <path d="M150 86 C152 66 168 62 174 72 C170 82 162 86 150 86 Z" fill="#15803d"/>
    """


def main():
    for row in VEGETABLE_CATALOGUE:
        slug = row[1]
        eng = row[2]
        color = row[-1]
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 240" width="320" height="240">
  <defs>
    <linearGradient id="bg-{slug}" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#f0fdf4"/>
      <stop offset="100%" stop-color="#ecfdf5"/>
    </linearGradient>
  </defs>
  <rect width="320" height="240" rx="24" fill="url(#bg-{slug})"/>
  <circle cx="264" cy="48" r="36" fill="{color}" opacity="0.08"/>
  <circle cx="52" cy="196" r="42" fill="#16a34a" opacity="0.07"/>
  {_shape_svg(slug, color)}
</svg>"""
        (OUT_DIR / f"{slug}.svg").write_text(svg, encoding="utf-8")

    # Default fallback
    (OUT_DIR / "default-veg.svg").write_text(
        f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 240" width="320" height="240">
  <rect width="320" height="240" rx="24" fill="#f0fdf4"/>
  {_shape_svg("palak", "#16a34a")}
</svg>""",
        encoding="utf-8",
    )
    print(f"Generated {len(VEGETABLE_CATALOGUE) + 1} SVG illustrations in {OUT_DIR}")


if __name__ == "__main__":
    main()
