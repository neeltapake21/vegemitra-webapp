from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .assignment_engine import generate_delivery_otp, generate_handover_otp
from .location_service import resolve_coordinates
from .models import (
    CODCollection,
    CustomerProfile,
    DeliveryAssignment,
    DeliveryPartner,
    Earnings,
    Order,
    OrderItem,
    OrderStatusHistory,
    PackageRecord,
    PartnerAssignment,
    Payment,
    PlatformSetting,
    PreparationPartner,
    PreparationTask,
    QualityInspection,
    Review,
    StorageRecord,
    User,
    Vegetable,
    VegetableCategory,
)
from .security import hash_secret, mask_payout_destination
from .state_machine import OrderStatus


VEGETABLE_CATALOGUE = [
    # 4 SIGNATURE READY-TO-COOK COMBO PACKS (VegMitra Hero Curations)
    ("ready-to-cook-packs", "everyday-curry-cut", "Everyday Curry Cut Pack", "डेली करी कट पैक", "रोजचा भाजी कट पॅक", "combo pack ready to cook curry onion tomato ginger garlic",
     "Onion, Tomato, Garlic, Ginger & Coriander triple-washed, peeled, and uniformly cut—straight to kadhai for any daily sabzi or dal.",
     ["Consistent Chop", "Finely Chopped", "Diced Mix"], 59, 99, 179, 185, 16, 12, True, "#133224"),
    ("ready-to-cook-packs", "stir-fry-mix", "Stir-Fry Mix Pack", "स्टर-फ्राई मिक्स पैक", "स्टर-फाय मिक्स पॅक", "combo pack capsicum carrot spring onion cabbage beans wok",
     "Crisp Capsicum strips, Carrot juliennes, Spring Onion greens, Cabbage & French Beans neatly portioned for zero-mess stir-fries and noodles.",
     ["Julienne Strips", "Uniform Diced", "Wok Cut"], 69, 119, 215, 220, 18, 12, True, "#65a30d"),
    ("ready-to-cook-packs", "sambar-ready-pack", "Sambar-Ready Pack", "सांबर रेडी पैक", "सांबार रेडी पॅक", "combo pack sambar lauki pumpkin drumstick tomato onion curry leaves",
     "Peeled Bottle Gourd & Pumpkin cubes, diced Tomato, Shallot/Onion, Green Chilli & fresh Curry Leaves—balanced south-Indian sambar prep in one pack.",
     ["Sambar Cubes", "Consistent Chop"], 65, 109, 195, 200, 16, 14, True, "#ea580c"),
    ("ready-to-cook-packs", "palak-paneer-prep-pack", "Palak Paneer Prep Pack", "पालक पनीर प्रेप पैक", "पालक पनीर प्रेप पॅक", "combo pack palak spinach tomato onion garlic ginger green",
     "Triple-washed baby Palak leaves paired with peeled Garlic, scraped Ginger, chopped Onion & Tomato—cuts 30 mins of dinner prep.",
     ["Blanch-Ready Leaves & Paste Base", "Finely Chopped"], 72, 125, 225, 230, 18, 14, True, "#15803d"),

    # 12 LEAFY VEGETABLES
    ("leafy-vegetables", "palak-spinach", "Palak / Spinach", "पालक", "पालक", "leafy greens iron saag paneer palak",
     "Tender, triple-washed baby and medium spinach leaves, stems trimmed and ready for palak paneer, dal palak, or smoothies.",
     ["Chopped", "Finely Chopped", "Cleaned & Sorted"], 22, 40, 75, 78, 10, 12, True, "#15803d"),
    ("leafy-vegetables", "methi-fenugreek", "Methi / Fenugreek Leaves", "मेथी", "मेथी", "methi fenugreek leafy paratha bhaji",
     "Hand-plucked tender methi leaves separated from fibrous stems, thoroughly rinsed and spun dry for aloo methi or thepla.",
     ["Cleaned & Sorted", "Chopped", "Finely Chopped"], 24, 44, 82, 85, 12, 15, True, "#16a34a"),
    ("leafy-vegetables", "shepu-dill", "Shepu / Dill Leaves", "सोया / शेपू", "शेपू", "shepu dill suva bhaji maharashtrian",
     "Fragrant feathery dill greens carefully picked, washed three times, and chopped for traditional Maharashtrian shepu bhaji.",
     ["Chopped", "Cleaned & Sorted", "Finely Chopped"], 22, 40, 76, 78, 10, 14, False, "#22c55e"),
    ("leafy-vegetables", "coriander-leaves", "Coriander Leaves", "हरा धनिया", "कोथिंबीर", "dhania kothimbir garnish chutney",
     "Aromatic fresh coriander sprigs, roots trimmed, washed in chilled water, and chopped or packed whole for chutney and garnish.",
     ["Finely Chopped", "Chopped", "Cleaned & Sorted"], 18, 32, 60, 62, 8, 10, True, "#16a34a"),
    ("leafy-vegetables", "mint-pudina", "Mint / Pudina", "पुदीना", "पुदिना", "pudina mint chutney raita refreshing",
     "Cooling garden-fresh mint leaves plucked cleanly off stalks, triple-rinsed for chutneys, biryanis, and summer drinks.",
     ["Cleaned & Sorted", "Finely Chopped", "Chopped"], 18, 34, 64, 66, 8, 10, False, "#10b981"),
    ("leafy-vegetables", "amaranth-chaulai", "Amaranth / Chaulai", "चौलाई", "माठ / लाल माठ", "chaulai lal math amaranth green red leafy",
     "Nutritious tender amaranth leaves and soft stems, cleaned of grit and chopped cleanly for quick stir-fries.",
     ["Chopped", "Cleaned & Sorted"], 22, 40, 76, 78, 10, 14, False, "#059669"),
    ("leafy-vegetables", "bathua", "Bathua", "बथुआ", "चाकवत", "bathua raita saag winter greens",
     "Seasonal tender bathua greens sorted leaf-by-leaf, washed thoroughly, and ready for bathua raita, paratha, or saag.",
     ["Cleaned & Sorted", "Chopped", "Finely Chopped"], 25, 46, 86, 88, 12, 15, False, "#15803d"),
    ("leafy-vegetables", "curry-leaves", "Curry Leaves", "कड़ी पत्ता", "कढीपत्ता", "kadi patta tadka tempering south indian",
     "Fragrant fresh curry leaf sprigs stripped or kept on stem, gently washed and air-dried for daily tadka.",
     ["Cleaned & Sorted", "Finely Chopped"], 15, 28, 52, 55, 6, 8, True, "#166534"),
    ("leafy-vegetables", "spring-onion-greens", "Spring Onion Greens", "हरा प्याज", "कांदा पात", "spring onion scallion kanda pat chinese",
     "Crisp green scallion stalks with tender white bulbs, trimmed, washed, and sliced into neat rings for fried rice or pithla.",
     ["Sliced", "Chopped", "Finely Chopped"], 24, 44, 82, 84, 9, 12, False, "#22c55e"),
    ("leafy-vegetables", "drumstick-leaves", "Drumstick Leaves", "सहजन की पत्तियां", "शेवग्याचा पाला", "moringa drumstick leaves shevga superfood",
     "Superfood moringa leaves painstakingly separated from thin twigs—saving 30 minutes of kitchen sorting.",
     ["Cleaned & Sorted", "Chopped"], 28, 52, 96, 98, 14, 18, False, "#15803d"),
    ("leafy-vegetables", "mustard-greens-sarson", "Mustard Greens / Sarson", "सरसों का साग", "मोहरीची भाजी", "sarson saag punjabi winter leafy",
     "Fresh peppery mustard greens with tender stalks, thoroughly washed and coarsely chopped for authentic sarson ka saag.",
     ["Chopped", "Cleaned & Sorted", "Finely Chopped"], 26, 48, 88, 90, 12, 15, False, "#16a34a"),
    ("leafy-vegetables", "lettuce", "Lettuce", "सलाद पत्ता", "लेट्यूस", "lettuce salad iceberg romaine bowl wrap",
     "Crisp, chilled salad lettuce leaves washed in purified water, torn or shredded for salads, wraps, and burgers.",
     ["Chopped", "Sliced", "Cleaned & Sorted"], 35, 65, 120, 125, 8, 10, False, "#4ade80"),

    # 27 REGULAR VEGETABLES
    ("daily-staples", "potato-aloo", "Potato / Aloo", "आलू", "बटाटा", "aloo batata potato fries sabzi",
     "Farm-fresh firm potatoes, peeled cleanly and cut into uniform cubes, wedges, or slices, packed fresh in food-grade pouches.",
     ["Peeled & Diced", "Diced", "Sliced", "Chopped", "Whole / Cleaned"], 16, 28, 52, 54, 8, 12, True, "#ca8a04"),
    ("daily-staples", "tomato", "Tomato", "टमाटर", "टोमॅटो", "tamatar tomato curry gravy salad",
     "Plump, ripe red desi/hybrid tomatoes washed clean and diced, chopped, or sliced neatly without crushing.",
     ["Chopped", "Finely Chopped", "Diced", "Sliced", "Whole / Cleaned"], 18, 34, 62, 64, 7, 10, True, "#dc2626"),
    ("daily-staples", "onion", "Onion", "प्याज", "कांदा", "pyaz kanda onion tadka biryani",
     "Pungent golden-pink cooking onions peeled, root-trimmed, and finely chopped, diced, or thinly sliced—zero tears for you.",
     ["Finely Chopped", "Chopped", "Sliced", "Diced"], 20, 38, 70, 72, 9, 12, True, "#b45309"),
    ("daily-staples", "red-onion", "Red Onion", "लाल प्याज", "लाल कांदा", "lal kanda red onion salad rings",
     "Crisp ruby-red onions ideal for salads, raita, and rich gravies, peeled and sliced or finely diced.",
     ["Sliced", "Finely Chopped", "Chopped", "Diced"], 22, 42, 78, 80, 9, 12, False, "#be123c"),
    ("aromatics-herbs", "green-chilli", "Green Chilli", "हरी मिर्च", "हिरवी मिरची", "mirchi chilli spicy tadka",
     "Fresh crisp green chillies de-stemmed, washed, and slit, chopped, or kept whole as per your spice style.",
     ["Cleaned & Sorted", "Chopped", "Finely Chopped", "Sliced"], 16, 30, 56, 58, 6, 8, True, "#16a34a"),
    ("daily-staples", "capsicum", "Capsicum", "शिमला मिर्च", "ढोबळी मिरची", "shimla mirch bell pepper paneer stir fry",
     "Crunchy green bell peppers de-seeded, core removed, and sliced into strips or diced evenly.",
     ["Diced", "Sliced", "Chopped", "Finely Chopped"], 28, 52, 96, 98, 8, 10, True, "#15803d"),
    ("roots-bulbs", "carrot", "Carrot", "गाजर", "गाजर", "gajar carrot halwa pulao salad",
     "Sweet vibrant orange/red carrots peeled, ends trimmed, and diced, julienned, or sliced cleanly.",
     ["Diced", "Sliced", "Chopped", "Peeled", "Finely Chopped"], 24, 44, 82, 85, 9, 12, True, "#ea580c"),
    ("roots-bulbs", "beetroot", "Beetroot", "चुकंदर", "बीट", "chukandar beetroot salad juice",
     "Earthy ruby beetroots thoroughly scrubbed, peeled, and neatly diced or sliced cleanly.",
     ["Peeled", "Diced", "Sliced", "Chopped"], 24, 44, 82, 85, 10, 14, False, "#9f1239"),
    ("daily-staples", "cabbage", "Cabbage", "पत्ता गोभी", "कोबी", "patta gobhi kobi cabbage manchurian sabzi",
     "Tight fresh green cabbage heads with outer leaves discarded, washed, and finely shredded or chopped.",
     ["Finely Chopped", "Sliced", "Chopped"], 18, 34, 62, 64, 8, 12, False, "#4d7c0f"),
    ("daily-staples", "cauliflower", "Cauliflower", "फूल गोभी", "फ्लॉवर", "phool gobhi cauliflower florets aloo gobi",
     "Snow-white cauliflower separated into clean bite-sized florets, inspected thoroughly, and salt-water rinsed.",
     ["Cleaned & Sorted", "Chopped", "Diced"], 26, 48, 88, 90, 11, 15, True, "#65a30d"),
    ("daily-staples", "brinjal-baingan", "Brinjal / Baingan", "बैंगन", "वांगी", "baingan vangi eggplant bharwa sabzi",
     "Glossy purple brinjals trimmed, inspected, and cubed or slit cleanly right before dispatch to preserve freshness.",
     ["Diced", "Sliced", "Chopped", "Whole / Cleaned"], 22, 42, 78, 80, 9, 12, False, "#7e22ce"),
    ("exotic-salads", "cucumber", "Cucumber", "खीरा", "काकडी", "kheera kakdi cucumber salad raita",
     "Cool crisp cucumbers washed, ends rubbed, peeled on request, and sliced or diced for fresh salads.",
     ["Sliced", "Diced", "Peeled", "Chopped"], 18, 34, 62, 64, 7, 10, True, "#16a34a"),
    ("gourds-pods", "bottle-gourd-lauki", "Bottle Gourd / Lauki", "लौकी", "दुधी भोपळा", "lauki dudhi bottle gourd sabzi dal",
     "Tender young bottle gourd peeled, seeds checked, and cubed uniformly for lauki chana dal or light sabzi.",
     ["Peeled & Diced", "Diced", "Chopped", "Peeled"], 20, 38, 70, 72, 10, 14, False, "#65a30d"),
    ("gourds-pods", "bitter-gourd-karela", "Bitter Gourd / Karela", "करेला", "कारले", "karela bitter gourd rings",
     "Fresh dark-green karela trimmed, de-seeded if sliced, and cut into crisp even rings or cubes.",
     ["Sliced", "Chopped", "Diced", "Cleaned & Sorted"], 24, 46, 86, 88, 11, 15, False, "#15803d"),
    ("gourds-pods", "ridge-gourd-turai", "Ridge Gourd / Turai", "तोरी / तुरई", "दोडका", "turai dodka ridge gourd sabzi",
     "Tender ridge gourd with sharp ridges neatly peeled, washed, and diced into uniform pieces.",
     ["Peeled & Diced", "Diced", "Chopped"], 24, 46, 84, 86, 11, 15, False, "#4d7c0f"),
    ("gourds-pods", "lady-finger-bhindi", "Lady Finger / Bhindi", "भिंडी", "भेंडी", "bhindi okra lady finger fry",
     "Tender snap-fresh bhindi washed, completely towel-dried to avoid stickiness, heads trimmed, and cut evenly.",
     ["Chopped", "Sliced", "Whole / Cleaned"], 25, 46, 86, 88, 12, 16, True, "#16a34a"),
    ("gourds-pods", "pumpkin", "Pumpkin", "कद्दू", "लाल भोपळा", "kaddu bhopla pumpkin sambar sabzi",
     "Sweet golden-orange pumpkin peeled cleanly, seeds scooped out, and cubed for sambar or bhopla bhaji.",
     ["Peeled & Diced", "Diced", "Chopped"], 20, 36, 68, 70, 10, 14, False, "#d97706"),
    ("roots-bulbs", "radish-mooli", "Radish / Mooli", "मूली", "मुळा", "mooli radish paratha salad sambar",
     "Crisp white mooli scrubbed, peeled, and sliced into rounds or finely chopped for stuffed parathas.",
     ["Peeled", "Sliced", "Finely Chopped", "Diced"], 18, 34, 62, 64, 9, 12, False, "#64748b"),
    ("gourds-pods", "french-beans", "French Beans", "फ्रेंच बीन्स", "फरसबी", "farasbi french beans pulao stir fry",
     "Crisp green beans with both ends snapped and strings removed, cut diagonally or chopped for pulao and poriyal.",
     ["Chopped", "Sliced", "Cleaned & Sorted"], 28, 52, 96, 98, 12, 16, True, "#15803d"),
    ("gourds-pods", "cluster-beans-gawar", "Cluster Beans / Gawar", "ग्वार फली", "गवार", "gawar phali cluster beans sabzi",
     "Tender cluster beans hand-snapped and de-stringed—eliminating tedious prep work for classic gawar bhaji.",
     ["Cleaned & Sorted", "Chopped"], 28, 52, 96, 98, 14, 18, False, "#4d7c0f"),
    ("gourds-pods", "green-peas-matar", "Green Peas / Matar", "हरा मटर", "मटार", "matar green peas shelled pods",
     "Sweet plump green peas freshly hand-shelled from crisp pods, washed, and packed ready to cook.",
     ["Cleaned & Sorted"], 36, 68, 128, 130, 14, 18, True, "#16a34a"),
    ("exotic-salads", "sweet-corn", "Sweet Corn", "स्वीट कॉर्न", "मका", "sweet corn kernels soup chaat",
     "Juicy golden sweet corn kernels neatly stripped off the cob, rinsed, and packed fresh.",
     ["Cleaned & Sorted", "Whole / Cleaned"], 30, 56, 105, 108, 10, 12, False, "#eab308"),
    ("exotic-salads", "broccoli", "Broccoli", "ब्रोकली", "ब्रोकली", "broccoli florets stir fry pasta salad",
     "Fresh dark-green broccoli separated into uniform bite-sized florets, washed in salted water, and drained dry.",
     ["Cleaned & Sorted", "Chopped", "Diced"], 45, 85, 160, 165, 10, 12, True, "#15803d"),
    ("exotic-salads", "mushroom", "Mushroom", "मशरूम", "मशरूम", "button mushroom sliced curry starter",
     "Firm white button mushrooms gently wiped, trimmed, and cleanly sliced or quartered just before pickup.",
     ["Sliced", "Chopped", "Whole / Cleaned"], 48, 90, 170, 175, 9, 10, False, "#78716c"),
    ("aromatics-herbs", "ginger", "Ginger", "अदरक", "आलं", "adrak ginger chai tadka paste",
     "Aromatic fresh ginger rhizomes washed, skin scraped clean, and julienned, finely chopped, or packed peeled.",
     ["Peeled", "Finely Chopped", "Sliced", "Whole / Cleaned"], 30, 56, 108, 110, 10, 12, False, "#b45309"),
    ("aromatics-herbs", "garlic", "Garlic", "लहसुन", "लसूण", "lahsun garlic peeled cloves tadka",
     "Plump aromatic garlic cloves completely hand-peeled—ready to drop straight into tadka, pasta, or chutney.",
     ["Peeled", "Finely Chopped", "Chopped"], 42, 78, 148, 152, 14, 18, True, "#a16207"),
    ("aromatics-herbs", "lemon", "Lemon", "नींबू", "लिंबू", "nimbu limbu lemon citrus",
     "Juicy yellow kagzi lemons washed clean and packed whole or neatly halved/wedged on request.",
     ["Whole / Cleaned", "Sliced"], 24, 44, 82, 85, 5, 6, False, "#eab308"),
]


def seed_database(db: Session) -> None:
    # 1. Platform Settings
    default_settings = [
        ("delivery_charge_inr", "25", "Standard hyperlocal delivery fee in INR"),
        ("free_delivery_threshold_inr", "299", "Cart subtotal above which delivery is free"),
        ("service_radius_km", "12.0", "Default hyperlocal matching radius in kilometers"),
        ("assignment_expiry_seconds", "1800", "Seconds before an unanswered prep offer reassigns"),
    ]
    for key, val, desc in default_settings:
        if not db.get(PlatformSetting, key):
            db.add(PlatformSetting(key=key, value=val, description=desc))

    # 2. Categories
    categories_spec = [
        ("Ready-to-Cook Packs", "ready-to-cook-packs", "Consistent cuts, zero prep mess & portion convenience for busy kitchens", False, 0),
        ("Leafy Vegetables", "leafy-vegetables", "Hand-sorted, triple-washed fresh greens ready for cooking", True, 1),
        ("Daily Staples", "daily-staples", "Everyday kitchen essentials peeled, diced, and chopped fresh", False, 2),
        ("Gourds & Pods", "gourds-pods", "De-stringed beans, shelled peas, and peeled gourds", False, 3),
        ("Roots & Bulbs", "roots-bulbs", "Scrubbed, peeled, and uniformly cut root vegetables", False, 4),
        ("Exotic & Salads", "exotic-salads", "Crisp salad greens, broccoli florets, corn, and mushrooms", False, 5),
        ("Aromatics & Herbs", "aromatics-herbs", "Peeled garlic, scraped ginger, chillies, and fresh citrus", False, 6),
    ]
    cat_by_slug: dict[str, VegetableCategory] = {}
    for name, slug, desc, is_leafy, order_idx in categories_spec:
        cat = db.scalar(select(VegetableCategory).where(VegetableCategory.slug == slug))
        if not cat:
            cat = VegetableCategory(
                name=name, slug=slug, description=desc, is_leafy=is_leafy, display_order=order_idx
            )
            db.add(cat)
            db.flush()
        cat_by_slug[slug] = cat

    # 3. 39 Indian Vegetables
    veg_by_slug: dict[str, Vegetable] = {}
    for row in VEGETABLE_CATALOGUE:
        (
            cat_slug, slug, eng, hin, mar, kw, desc, cuts,
            p250, p500, p1000, pcustom, prep_fee, prep_mins, is_pop, _color
        ) = row
        veg = db.scalar(select(Vegetable).where(Vegetable.slug == slug))
        if not veg:
            veg = Vegetable(
                category_id=cat_by_slug[cat_slug].id,
                slug=slug,
                english_name=eng,
                hindi_name=hin,
                marathi_name=mar,
                keywords=kw,
                description=desc,
                image_url=f"/vegetables/{slug}.jpg",
                available_cut_options_json=json.dumps(cuts),
                available_quantities_json=json.dumps(["250g", "500g", "1kg", "custom"]),
                base_price_250g=float(p250),
                base_price_500g=float(p500),
                base_price_1kg=float(p1000),
                price_per_kg_custom=float(pcustom),
                prep_fee_per_packet=float(prep_fee),
                prep_time_minutes=prep_mins,
                is_available=True,
                is_popular=is_pop,
            )
            db.add(veg)
            db.flush()
        elif veg.image_url == f"/vegetables/{slug}.svg":
            veg.image_url = f"/vegetables/{slug}.jpg"
        veg_by_slug[slug] = veg

    # 4. Demo Users (only seed if admin user does not exist yet)
    existing_admin = db.scalar(select(User).where(User.mobile == "9820099001"))
    if existing_admin:
        db.commit()
        return

    demo_pw_hash = hash_secret("VegMitra@123")

    # Admin
    admin_user = User(
        full_name="Ananya Deshpande (Ops Admin)",
        mobile="9820099001",
        email="admin@vegmitra.demo",
        password_hash=demo_pw_hash,
        role="admin",
    )
    db.add(admin_user)

    # Customers
    riya = User(
        full_name="Riya Sharma",
        mobile="9820011001",
        email="riya@vegmitra.demo",
        password_hash=demo_pw_hash,
        role="customer",
    )
    aarav = User(
        full_name="Aarav Joshi",
        mobile="9820011002",
        email="aarav@vegmitra.demo",
        password_hash=demo_pw_hash,
        role="customer",
    )
    db.add_all([riya, aarav])
    db.flush()
    db.add_all([
        CustomerProfile(user_id=riya.id, preferred_locality="Kothrud, Pune", preferred_pincode="411038"),
        CustomerProfile(user_id=aarav.id, preferred_locality="Karve Nagar, Pune", preferred_pincode="411052"),
    ])

    # Preparation Partners (Women-led micro-entrepreneurs / Clean Kitchen Owners)
    sunita_u = User(
        full_name="Sunita Deshmukh",
        mobile="9820022001",
        email="sunita@vegmitra.demo",
        password_hash=demo_pw_hash,
        role="prep_partner",
    )
    kavita_u = User(
        full_name="Kavita Kulkarni",
        mobile="9820022002",
        email="kavita@vegmitra.demo",
        password_hash=demo_pw_hash,
        role="prep_partner",
    )
    meena_u = User(
        full_name="Meena Patil",
        mobile="9820022003",
        email="meena@vegmitra.demo",
        password_hash=demo_pw_hash,
        role="prep_partner",
    )
    db.add_all([sunita_u, kavita_u, meena_u])
    db.flush()

    lat_k, lng_k, _ = resolve_coordinates("Kothrud, Pune", "411038")
    lat_kn, lng_kn, _ = resolve_coordinates("Karve Nagar, Pune", "411052")
    lat_b, lng_b, _ = resolve_coordinates("Baner, Pune", "411045")

    sunita_p = PreparationPartner(
        user_id=sunita_u.id,
        residential_address="Flat 4, Shanti Niketan Society, Paud Road, Kothrud, Pune",
        locality="Kothrud, Pune",
        pincode="411038",
        lat=lat_k,
        lng=lng_k,
        service_radius_km=12.0,
        store_name="Sunita's Clean Kitchen",
        fssai_reg_no="FSSAI-21526179000412",
        cold_storage_verified=True,
        verification_status="approved",
        identity_doc_ref="AADHAAR-VERIFIED-201",
        hygiene_training_status="completed",
        payout_method="UPI",
        payout_upi_or_bank_masked=mask_payout_destination("sunita.deshmukh@okicici"),
        payout_account_holder="Sunita Deshmukh",
        is_online=True,
        preferred_working_hours="07:00 AM - 08:00 PM",
        can_handle_leafy=True,
        max_active_orders=4,
        active_orders_count=1,
        rating_avg=4.9,
        rating_count=18,
        total_completed=42,
    )
    kavita_p = PreparationPartner(
        user_id=kavita_u.id,
        residential_address="B-12, Anand Park, Karve Nagar, Pune",
        locality="Karve Nagar, Pune",
        pincode="411052",
        lat=lat_kn,
        lng=lng_kn,
        service_radius_km=12.0,
        store_name="Kavita Home Prep Hub",
        fssai_reg_no="FSSAI-21526179000588",
        cold_storage_verified=True,
        verification_status="approved",
        identity_doc_ref="AADHAAR-VERIFIED-202",
        hygiene_training_status="completed",
        payout_method="UPI",
        payout_upi_or_bank_masked=mask_payout_destination("kavita.k@oksbi"),
        payout_account_holder="Kavita Kulkarni",
        is_online=True,
        preferred_working_hours="08:00 AM - 07:00 PM",
        can_handle_leafy=True,
        max_active_orders=4,
        active_orders_count=0,
        rating_avg=4.8,
        rating_count=11,
        total_completed=27,
    )
    meena_p = PreparationPartner(
        user_id=meena_u.id,
        residential_address="Row House 7, Balewadi Phata, Baner, Pune",
        locality="Baner, Pune",
        pincode="411045",
        lat=lat_b,
        lng=lng_b,
        service_radius_km=5.0,
        store_name="Meena Fresh Creations",
        fssai_reg_no="FSSAI-PENDING-203",
        cold_storage_verified=False,
        verification_status="pending",
        identity_doc_ref="AADHAAR-PENDING-203",
        hygiene_training_status="completed",
        payout_method="UPI",
        payout_upi_or_bank_masked=mask_payout_destination("meena.patil@ybl"),
        payout_account_holder="Meena Patil",
        is_online=False,
        preferred_working_hours="09:00 AM - 06:00 PM",
        can_handle_leafy=True,
    )
    db.add_all([sunita_p, kavita_p, meena_p])

    # Delivery Partners
    rohan_u = User(
        full_name="Rohan Shinde",
        mobile="9820033001",
        email="rohan@vegmitra.demo",
        password_hash=demo_pw_hash,
        role="delivery_partner",
    )
    vikram_u = User(
        full_name="Vikram Pawar",
        mobile="9820033002",
        email="vikram@vegmitra.demo",
        password_hash=demo_pw_hash,
        role="delivery_partner",
    )
    db.add_all([rohan_u, vikram_u])
    db.flush()

    rohan_dp = DeliveryPartner(
        user_id=rohan_u.id,
        residential_address="Lane 3, Vanaz Corner, Kothrud, Pune",
        service_area="Kothrud, Pune",
        pincode="411038",
        lat=lat_k,
        lng=lng_k,
        vehicle_type="Electric Scooter",
        driving_licence_no="MH12-20210045912",
        driving_licence_verified=True,
        identity_verified=True,
        verification_status="approved",
        is_online=True,
        active_deliveries_count=0,
        rating_avg=4.9,
        rating_count=22,
        total_deliveries=64,
    )
    vikram_dp = DeliveryPartner(
        user_id=vikram_u.id,
        residential_address="Near Balewadi High Street, Baner, Pune",
        service_area="Baner, Pune",
        pincode="411045",
        lat=lat_b,
        lng=lng_b,
        vehicle_type="Two-Wheeler",
        driving_licence_no="MH12-20220088123",
        driving_licence_verified=False,
        identity_verified=False,
        verification_status="pending",
        is_online=False,
    )
    db.add_all([rohan_dp, vikram_dp])
    db.flush()

    now = datetime.now(timezone.utc)

    # 5. Seed Sample Orders
    # Order 1: Completed / Delivered order for Riya (with released earnings & review)
    o1 = Order(
        order_code="VM-261204-DEMO1",
        customer_id=riya.id,
        customer_name_snapshot="Riya Sharma",
        customer_mobile_snapshot="9820011001",
        delivery_address_snapshot="Flat 302, Green Meadows, Ideal Colony, Kothrud, Pune",
        area_locality="Kothrud, Pune",
        landmark="Near Ideal Colony Metro Station",
        pincode="411038",
        delivery_lat=lat_k,
        delivery_lng=lng_k,
        delivery_instructions="Ring bell once and leave on shoe rack if busy",
        delivery_slot="Evening Express (6 PM - 7 PM)",
        status=OrderStatus.DELIVERED.value,
        payment_method="UPI_DEMO",
        payment_status="demo_paid",
        items_subtotal=140.0,
        prep_fee_total=38.0,
        delivery_charge=25.0,
        total_amount=203.0,
        assigned_prep_partner_id=sunita_p.id,
        assigned_delivery_partner_id=rohan_dp.id,
        estimated_prep_minutes=18,
        estimated_delivery_at=now - timedelta(hours=3),
        prep_substage="ready_for_pickup",
        hygiene_confirmed=True,
        batch_code="VM-B-001-01",
        prep_completed_at=now - timedelta(hours=3, minutes=20),
        shelf_life_hours=24,
        delivery_substage="delivered",
        created_at=now - timedelta(hours=4),
        updated_at=now - timedelta(hours=3),
    )
    db.add(o1)
    db.flush()
    db.add_all([
        OrderItem(
            order_id=o1.id, vegetable_id=veg_by_slug["palak-spinach"].id,
            vegetable_name_snapshot="Palak / Spinach (पालक)", quantity_label="500g", quantity_grams=500,
            packets=1, cut_preference="Chopped", unit_price=40.0, line_total=40.0, prep_fee=10.0, is_prepped_checked=True
        ),
        OrderItem(
            order_id=o1.id, vegetable_id=veg_by_slug["tomato"].id,
            vegetable_name_snapshot="Tomato (टमाटर)", quantity_label="500g", quantity_grams=500,
            packets=1, cut_preference="Chopped", unit_price=34.0, line_total=34.0, prep_fee=7.0, is_prepped_checked=True
        ),
        OrderItem(
            order_id=o1.id, vegetable_id=veg_by_slug["green-peas-matar"].id,
            vegetable_name_snapshot="Green Peas / Matar (हरा मटर)", quantity_label="500g", quantity_grams=500,
            packets=1, cut_preference="Cleaned & Sorted", unit_price=66.0, line_total=66.0, prep_fee=21.0, is_prepped_checked=True
        ),
    ])
    db.add(Payment(
        order_id=o1.id, method="UPI_DEMO", gateway="simulated_razorpay_adapter",
        gateway_order_ref="sim_rzp_demo1", gateway_payment_ref="sim_pay_demo1",
        amount=203.0, status="simulated_success", is_simulated=True,
    ))
    for st in [
        OrderStatus.PAYMENT_PENDING.value,
        OrderStatus.FINDING_PREP_PARTNER.value,
        OrderStatus.PARTNER_ASSIGNED.value,
        OrderStatus.PARTNER_ACCEPTED.value,
        OrderStatus.PREPARATION_STARTED.value,
        OrderStatus.PACKAGING_COMPLETED.value,
        OrderStatus.READY_FOR_PICKUP.value,
        OrderStatus.DELIVERY_ASSIGNED.value,
        OrderStatus.PICKED_UP.value,
        OrderStatus.OUT_FOR_DELIVERY.value,
        OrderStatus.OTP_VERIFIED.value,
        OrderStatus.DELIVERED.value,
    ]:
        db.add(OrderStatusHistory(
            order_id=o1.id, from_status=None, to_status=st, changed_by_role="system",
            note=f"Demo lifecycle stage: {st}"
        ))
    db.add_all([
        Earnings(user_id=sunita_u.id, role="prep_partner", order_id=o1.id, amount=32.3, status="released", released_at=now - timedelta(hours=3)),
        Earnings(user_id=rohan_u.id, role="delivery_partner", order_id=o1.id, amount=26.5, status="released", released_at=now - timedelta(hours=3)),
        Review(order_id=o1.id, customer_id=riya.id, prep_partner_id=sunita_p.id, delivery_partner_id=rohan_dp.id, prep_rating=5, delivery_rating=5, comment="Palak was washed so cleanly and potatoes were evenly diced!"),
    ])

    # Order 2: Ready for Pickup (Delivery Partner Rohan can immediately claim and test OTP flow!)
    o2 = Order(
        order_code="VM-261204-READY2",
        customer_id=aarav.id,
        customer_name_snapshot="Aarav Joshi",
        customer_mobile_snapshot="9820011002",
        delivery_address_snapshot="204, Sai Residency, Cummins College Road, Karve Nagar, Pune",
        area_locality="Karve Nagar, Pune",
        landmark="Opposite Cummins Gate 2",
        pincode="411052",
        delivery_lat=lat_kn,
        delivery_lng=lng_kn,
        delivery_instructions="Call on arrival",
        delivery_slot="Express (45-60 mins)",
        status=OrderStatus.READY_FOR_PICKUP.value,
        payment_method="COD",
        payment_status="cod_pending",
        items_subtotal=104.0,
        prep_fee_total=20.0,
        delivery_charge=25.0,
        total_amount=149.0,
        assigned_prep_partner_id=kavita_p.id,
        estimated_prep_minutes=15,
        estimated_delivery_at=now + timedelta(minutes=25),
        prep_substage="ready_for_pickup",
        hygiene_confirmed=True,
        batch_code="VM-B-002-02",
        prep_completed_at=now - timedelta(minutes=5),
        shelf_life_hours=24,
        created_at=now - timedelta(minutes=25),
        updated_at=now - timedelta(minutes=5),
    )
    db.add(o2)
    db.flush()
    db.add_all([
        OrderItem(
            order_id=o2.id, vegetable_id=veg_by_slug["methi-fenugreek"].id,
            vegetable_name_snapshot="Methi / Fenugreek Leaves (मेथी)", quantity_label="500g", quantity_grams=500,
            packets=1, cut_preference="Cleaned & Sorted", unit_price=44.0, line_total=44.0, prep_fee=12.0, is_prepped_checked=True
        ),
        OrderItem(
            order_id=o2.id, vegetable_id=veg_by_slug["potato-aloo"].id,
            vegetable_name_snapshot="Potato / Aloo (आलू)", quantity_label="1kg", quantity_grams=1000,
            packets=1, cut_preference="Peeled & Diced", unit_price=52.0, line_total=52.0, prep_fee=8.0, is_prepped_checked=True
        ),
    ])
    db.add(Payment(
        order_id=o2.id, method="COD", gateway="cash_on_delivery",
        gateway_order_ref="cod_VM-261204-READY2", amount=149.0, status="cod_pending", is_simulated=False,
    ))
    db.add(PartnerAssignment(
        order_id=o2.id, partner_id=kavita_p.id, status="accepted", distance_km=0.5,
        prep_earnings=17.0, offered_at=now - timedelta(minutes=24), expires_at=now - timedelta(minutes=20),
        responded_at=now - timedelta(minutes=23),
    ))
    db.add(Earnings(user_id=kavita_u.id, role="prep_partner", order_id=o2.id, amount=17.0, status="locked"))
    db.add(QualityInspection(
        order_id=o2.id, prep_partner_id=kavita_p.id,
        correct_vegetable=True, correct_quantity=True, correct_cutting_preference=True,
        clean_preparation=True, properly_sealed_packaging=True, no_visible_contamination=True,
        correct_order_label=True, passed=True,
    ))
    db.add(PackageRecord(
        order_id=o2.id, prep_partner_id=kavita_p.id, package_code="VM-B-002-02",
        packet_count=2, label_summary="Methi 500g Cleaned, Potato 1kg Peeled & Diced",
    ))
    db.add(StorageRecord(
        order_id=o2.id, prep_partner_id=kavita_p.id, storage_unit_id="FRIDGE-KN-01",
        temperature_c=3.2, is_refrigerated_confirmed=True, temperature_alert=False,
        stored_at=now - timedelta(minutes=8),
    ))
    db.add(CODCollection(
        order_id=o2.id, amount_due=149.0, amount_collected=0.0, collection_status="pending",
    ))
    db.add(PreparationTask(
        order_id=o2.id, prep_partner_id=kavita_p.id, workflow_step="ready_for_pickup",
        ingredient_verified=True, potable_wash_confirmed=True, cutting_weighted_confirmed=True,
        started_at=now - timedelta(minutes=22), completed_at=now - timedelta(minutes=5),
    ))
    generate_handover_otp(db, o2)
    db.add(OrderStatusHistory(
        order_id=o2.id, from_status=None, to_status=OrderStatus.READY_FOR_PICKUP.value,
        changed_by_role="prep_partner", note="Packed, stored at 3.2°C by Kavita Home Prep Hub; Handover OTP generated."
    ))

    # Order 3: Active prep order in Sunita's queue so Prep Dashboard immediately shows active workflow
    o3 = Order(
        order_code="VM-261204-PREP3",
        customer_id=riya.id,
        customer_name_snapshot="Riya Sharma",
        customer_mobile_snapshot="9820011001",
        delivery_address_snapshot="Flat 302, Green Meadows, Ideal Colony, Kothrud, Pune",
        area_locality="Kothrud, Pune",
        landmark="Near Ideal Colony Metro Station",
        pincode="411038",
        delivery_lat=lat_k,
        delivery_lng=lng_k,
        delivery_slot="Express (45-60 mins)",
        status=OrderStatus.PREPARATION_STARTED.value,
        payment_method="UPI_DEMO",
        payment_status="demo_paid",
        items_subtotal=102.0,
        prep_fee_total=26.0,
        delivery_charge=25.0,
        total_amount=153.0,
        assigned_prep_partner_id=sunita_p.id,
        estimated_prep_minutes=18,
        estimated_delivery_at=now + timedelta(minutes=35),
        prep_substage="washing",
        created_at=now - timedelta(minutes=10),
        updated_at=now - timedelta(minutes=4),
    )
    db.add(o3)
    db.flush()
    db.add_all([
        OrderItem(
            order_id=o3.id, vegetable_id=veg_by_slug["lady-finger-bhindi"].id,
            vegetable_name_snapshot="Lady Finger / Bhindi (भिंडी)", quantity_label="500g", quantity_grams=500,
            packets=1, cut_preference="Chopped", unit_price=46.0, line_total=46.0, prep_fee=12.0, is_prepped_checked=True
        ),
        OrderItem(
            order_id=o3.id, vegetable_id=veg_by_slug["onion"].id,
            vegetable_name_snapshot="Onion (प्याज)", quantity_label="500g", quantity_grams=500,
            packets=1, cut_preference="Finely Chopped", unit_price=38.0, line_total=38.0, prep_fee=9.0, is_prepped_checked=False
        ),
        OrderItem(
            order_id=o3.id, vegetable_id=veg_by_slug["coriander-leaves"].id,
            vegetable_name_snapshot="Coriander Leaves (हरा धनिया)", quantity_label="250g", quantity_grams=250,
            packets=1, cut_preference="Finely Chopped", unit_price=18.0, line_total=18.0, prep_fee=5.0, is_prepped_checked=False
        ),
    ])
    db.add(Payment(
        order_id=o3.id, method="UPI_DEMO", gateway="simulated_razorpay_adapter",
        gateway_order_ref="sim_rzp_demo3", gateway_payment_ref="sim_pay_demo3",
        amount=153.0, status="simulated_success", is_simulated=True,
    ))
    db.add(PartnerAssignment(
        order_id=o3.id, partner_id=sunita_p.id, status="accepted", distance_km=0.4,
        prep_earnings=22.1, offered_at=now - timedelta(minutes=9), expires_at=now - timedelta(minutes=5),
        responded_at=now - timedelta(minutes=8),
    ))
    db.add(Earnings(user_id=sunita_u.id, role="prep_partner", order_id=o3.id, amount=22.1, status="locked"))
    db.add(PreparationTask(
        order_id=o3.id, prep_partner_id=sunita_p.id, workflow_step="washing",
        ingredient_verified=True, potable_wash_confirmed=False, cutting_weighted_confirmed=False,
        prep_deadline_at=now + timedelta(minutes=15), started_at=now - timedelta(minutes=4),
    ))
    db.add(OrderStatusHistory(
        order_id=o3.id, from_status=OrderStatus.PARTNER_ACCEPTED.value, to_status=OrderStatus.PREPARATION_STARTED.value,
        changed_by_role="prep_partner", note="Sunita started washing vegetables."
    ))

    db.commit()
