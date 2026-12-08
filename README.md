# VegMitra — Women-Powered Ready-to-Cook Marketplace & Micro-Employment Platform

VegMitra (*"Fresh prep. Faster cooking. Stronger women."*, Founder: **Bhakti Jokare**) is a full-stack hyperlocal marketplace connecting busy households with verified neighborhood women kitchen owners ("Women Sellers") who wash, peel, chop, batch-label, and seal fresh ready-to-cook vegetables and combo packs, paired with OTP-verified local riders.

---

## 1. Architecture Overview

| Layer | Technology | Notes |
|---|---|---|
| **Frontend** | React 19, TypeScript, Vite, Tailwind CSS, Lucide Icons | Mobile-first storefront + 3 role dashboards (`/prep`, `/delivery`, `/admin`) |
| **Backend** | Python 3.12, FastAPI, SQLAlchemy 2.0, Pydantic v2, WebSockets | REST APIs, JWT (`bcrypt` + `HS256`), strict order state machine, atomic partner claiming |
| **Database** | SQLAlchemy 2.0 (SQLite WAL default / PostgreSQL via `DATABASE_URL`) | 20 relational tables with foreign keys, indexes, and transaction safety |
| **Real-time** | FastAPI WebSockets (`/ws/notifications`) + DB Notifications | Live status updates across Customer, Prep Partner, Delivery Partner & Admin |

### Why SQLAlchemy + Default SQLite with PostgreSQL Support?
The schema uses standard SQLAlchemy 2.0 relational models (`Users`, `CustomerProfiles`, `PreparationPartners`, `DeliveryPartners`, `Vegetables`, `VegetableCategories`, `CartItems`, `Addresses`, `Orders`, `OrderItems`, `PartnerAssignments`, `DeliveryAssignments`, `Payments`, `Earnings`, `Payouts`, `Reviews`, `Notifications`, `OrderStatusHistory`, `OTPVerifications`, `PlatformSettings`, `Complaints`).
- In **development/demo**, it defaults to zero-config local SQLite (`backend/vegmitra.db`) with `WAL` mode and `PRAGMA foreign_keys=ON`.
- In **production**, set `DATABASE_URL=postgresql+psycopg://user:pass@host:5432/vegmitra` in `.env`.

---

## 2. Honest Development / Demo Mode

When external API keys (`RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `GOOGLE_MAPS_API_KEY`) are not set in `.env`:
- **Payments (`UPI_DEMO`)**: Uses `SimulatedUPIDemoAdapter` (`is_simulated=True`, `payment_status='demo_paid'`). Clearly labeled in UI and database as a simulated payment environment—never marked as a real live bank/Razorpay charge.
- **Location Services**: Uses hyperlocal Pune/Bengaluru/Mumbai coordinates & Haversine/Google Routes fallback (`mode=development_fallback` unless `GOOGLE_MAPS_API_KEY` is configured).
- **Two-Stage 6-Digit OTP**: Uses `secrets.randbelow(1_000_000):06d` hashed OTPs with 5-minute configurable expiry, 5-attempt caps, resend cooldowns, atomic single-use verification, and secret-free `OTPAuditLog` auditing for both Prep→Rider Handover OTP and Rider→Customer Delivery OTP.
- **Agentic AI (`google-genai`)**: Centralized orchestrator (`backend/app/services/ai/`) managing 6 specialized agents (`Order Management`, `Preparation & Quality Monitoring`, `Delivery Optimization`, `Customer Retention & RFM Churn`, `Business Intelligence`, `Customer Support`) with schema-validated tool execution, Human Approval Queue (`AIApprovalRequest`), and 4 Admin-controlled operating modes (`ai_disabled`, `ai_assisted`, `agentic_mode`, `admin_approval_required`). When `GEMINI_API_KEY` is unset, agents fall back transparently to deterministic DB-grounded logic.

To switch to production integrations:
1. Set `VEGMITRA_ENV=production` and a strong `SECRET_KEY`.
2. Add `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET`.
3. Add `GOOGLE_MAPS_API_KEY` and `VITE_GOOGLE_MAPS_API_KEY` plus Twilio/MSG91 credentials for SMS.
4. Set `GEMINI_API_KEY` and `GEMINI_MODEL` (e.g. `gemini-2.5-flash`) exclusively in backend `.env` (never in `VITE_*`).

### New AI, Retention & Security Environment Variables
- `GEMINI_API_KEY`: Backend-only Google Gemini API key (never exposed to frontend or logs).
- `GEMINI_MODEL`: Supported Gemini model ID (default: `gemini-2.5-flash`).
- `GEMINI_AGENT_MODE`: Enables/configures agentic mode (`true` / `false`).
- `AI_OPERATING_MODE`: Default mode (`ai_disabled` | `ai_assisted` | `agentic_mode` | `admin_approval_required`).
- `OTP_EXPIRY_MINUTES` / `HANDOVER_OTP_EXPIRY_MINUTES`: Expiry window in minutes (default: `5`).
- `OTP_RESEND_COOLDOWN_SECONDS`: Cooldown between active OTP regenerations (default: `30`).

### Schema Migration
On startup, `run_schema_migrations(engine)` automatically creates all AI/RFM/retention/support/OTP audit tables and adds any missing columns (`ALTER TABLE`) idempotently without losing existing customer or order data.

---

## 3. Running the Application Locally

### Prerequisites
- Python 3.11+
- Node.js 20+ / npm 10+

### 1. Start the Backend (FastAPI)
```powershell
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
On startup, the backend automatically creates all tables and seeds:
- 7 categories including **Ready-to-Cook Packs** (Everyday Curry Cut, Stir-Fry Mix, Sambar-Ready Pack, Palak Paneer Prep Pack) and **39+ Indian vegetables** with English, Hindi & Marathi names
- Demo accounts for all 4 roles
- Sample orders across `delivered`, `ready_for_pickup`, and `preparation_started` states

### 2. Start the Frontend (Vite + React)
In a separate terminal:
```powershell
cd frontend
npm install   # if not already installed
npm run dev
```
Open **http://localhost:5173** in your browser. Vite proxies `/api`, `/ws`, and `/uploads` to `http://127.0.0.1:8000`.

### 3. Run Automated Tests
```powershell
cd backend
python -m pytest -v
```

---

## 4. Development Demo Credentials (Dev Mode Only)

> **Note**: Do not use demo credentials in production (`VEGMITRA_ENV=production`). All seeded demo accounts use password **`VegMitra@123`**.

| Role | Name | Mobile / Identifier | Locality & Status |
|---|---|---|---|
| **Customer** | Riya Sharma | `9820011001` / `riya@vegmitra.demo` | Kothrud, Pune |
| **Customer** | Aarav Joshi | `9820011002` / `aarav@vegmitra.demo` | Karve Nagar, Pune |
| **Women Seller (Verified)** | Sunita Deshmukh (*Sunita's Clean Kitchen*) | `9820022001` / `sunita@vegmitra.demo` | Kothrud, Pune (Online, Approved, FSSAI) |
| **Women Seller (Verified)** | Kavita Kulkarni (*Kavita Home Prep Hub*) | `9820022002` / `kavita@vegmitra.demo` | Karve Nagar, Pune (Online, Approved, FSSAI) |
| **Women Seller (Pending)** | Meena Patil (*Meena Fresh Creations*) | `9820022003` / `meena@vegmitra.demo` | Baner, Pune (Pending Admin Approval) |
| **Rider Partner (Verified)** | Rohan Shinde | `9820033001` / `rohan@vegmitra.demo` | Kothrud, Pune (Online, Approved) |
| **Rider Partner (Pending)** | Vikram Pawar | `9820033002` / `vikram@vegmitra.demo` | Baner, Pune (Pending Admin Approval) |
| **Admin Cloud** | Ananya Deshpande | `9820099001` / `admin@vegmitra.demo` | VegMitra Cloud Ops Control |

---

## 5. End-to-End Verification Flow
1. Log in as **Riya (Customer)** (`9820011001`), search for Palak / Methi / Tomato / Potato, select cutting styles, add to cart, and checkout via **Simulated UPI** or **Cash on Delivery**.
2. Log in as **Sunita (Prep Partner)** (`9820022001`) at `/prep`, accept the incoming request, tick the vegetable checklist, confirm the hygiene checklist, and click **Mark Ready for Pickup**.
3. Log in as **Rohan (Delivery Partner)** (`9820033001`) at `/delivery`, claim the ready pickup, advance to **Out for Delivery**, enter the 4-digit OTP shown on Riya's `/orders` tracking page (and confirm COD cash if COD), and click **Verify OTP & Complete**.
4. Verify both Sunita and Rohan's earnings automatically transition from `locked` to `released`.
