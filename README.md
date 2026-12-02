# CabZy — Real-Time Taxi Booking & Fleet Dispatch System

CabZy is a full-stack Django web application for city taxi booking, real-time route mapping, driver dispatch, and payment transaction management. It provides dedicated portals for **Passengers (Riders)**, **Driver Partners**, and **Fleet Administrators**.

---

## Key Features

### 1. Passenger (Rider) Portal
- **Interactive Live Route Map:** Powered by **Leaflet.js** + **Esri World Street Map** tiles (100% free, zero API key required), **Photon / Nominatim** location auto-suggestions, and **OSRM** real-time driving route & fare calculation.
- **Live Ride Tracking & OTP Verification:** Real-time polling updates trip status (`Pending` → `Approved` → `Picked Up` → `Dropped Off` → `Completed`) with a 4-digit Ride Start PIN (OTP).
- **Booking History & Confirmations:** Dedicated confirmation tickets with printable invoices and status timelines.
- **Flexible Payment Options:** Pay pending fares via **Online Payment (Razorpay Demo)** or **Cash on Delivery (COD)**, and view a dedicated **Payment Transactions** ledger (`/user/payments/`).

### 2. Driver Partner Console
- **GPS Fleet Radar:** Live route & base positioning map on the driver dashboard.
- **Duty Status Toggle:** Switch between `Available`, `On Trip`, and `Offline` in real time.
- **Unified Dispatch Roster:** Filter assigned rides (`All`, `Pending`, `Approved`, `Rejected`, `Completed`) and manage rides via a clean `Actions ▾` dropdown (`Accept Ride`, `Reject Ride`, `Verify OTP & Start Trip`, `Drop Off Passenger`, `Call Passenger`).

### 3. Admin Fleet & Dispatch Console
- **Bookings Log (`/bookings/`):** Server-side pagination, status filter pills, multi-field search, and `Actions ▾` controls.
- **Drivers Fleet Directory (`/drivers/`):** Duty status filters, pagination, search, and driver dossier management.
- **Taxis Fleet (`/taxis/`):** Vehicle type/route filters, availability toggles, and driver assignment.
- **Payment Ledger (`/payments/`):** Financial KPIs (Total Volume, Settled, Pending, Online vs. COD breakdown), filter pills, digital vouchers, and direct settlement controls.
- **Most Recent First Ordering:** All lists across user, driver, and admin portals are ordered by `(-created_at, -id)`.

---

## Tech Stack

- **Backend:** Python 3.12, Django
- **Database:** SQLite3 (default, PostgreSQL-ready)
- **Frontend:** HTML5, CSS3 (`tokens.css`), Bootstrap 5, Bootstrap Icons
- **Maps & Routing:** Leaflet.js, Esri World Street Map, OpenStreetMap Nominatim, Photon Geocoder, OSRM Routing API

---

## Quick Start & Setup

1. **Clone the repository and activate your virtual environment:**
   ```bash
   python -m venv venv
   # Windows:
   venv\Scripts\activate
   # macOS/Linux:
   source venv/bin/activate
   ```

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Apply database migrations:**
   ```bash
   python manage.py migrate
   ```

4. **Populate seed data:**
   ```bash
   python manage.py seed_data
   ```
   *(Optional: pass `--reset` to clear existing demo records and re-seed from scratch: `python manage.py seed_data --reset`)*

5. **Run the development server:**
   ```bash
   python manage.py runserver
   ```
   Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/) in your browser.

---

## Demo Accounts (Seed Data)

After running `python manage.py seed_data`, you can sign in with the following demo accounts:

| Role | Portal URL | Email / Username | Password |
| :--- | :--- | :--- | :--- |
| **Admin Dispatcher** | `/admin-login/` | `admin` (`admin@cabzy.in`) | `admin123` |
| **Rider (Passenger)** | `/` | `aarav.patel@example.com` | `rider123` |
| **Driver Partner** | `/` (Driver tab) | `rajesh.driver@cabzy.in` | `driver123` |

---

## Screenshots

### Rider & Driver Login Portal
![Rider and Driver Login Portal](docs/screenshots/login_portal.png)

### Admin Bookings Log (Pagination & Actions Dropdown)
![Admin Bookings Log](docs/screenshots/admin_bookings.png)

### Fleet Drivers Directory
![Fleet Drivers Directory](docs/screenshots/admin_drivers.png)

### Taxis Fleet Directory
![Taxis Fleet Directory](docs/screenshots/admin_taxis.png)

---

## Key Routes

| Route | Description |
| :--- | :--- |
| `/` | Rider & Driver Login Portal |
| `/user/dashboard/` | Passenger booking dashboard & live route map |
| `/user/booking-history/` | Passenger ride history |
| `/user/payments/` | Dedicated passenger payment transactions & receipts |
| `/driver/dashboard/` | Driver Partner Console & GPS Fleet Radar |
| `/driver/bookings/` | Driver assigned bookings roster |
| `/bookings/` | Admin bookings log with filters & pagination |
| `/drivers/` | Admin drivers directory with filters & pagination |
| `/taxis/` | Admin fleet taxis directory |
| `/payments/` | Admin payment ledger & settlement dashboard |
