# VacciBook – Smart Vaccination Booking System

A mini-project built with Flask and MySQL.

## Features
- Admin: manage hospitals, vaccines, and slots (`/admin_home`)
- User: register, login, view slots, book, and view bookings (`/user_home`, `/view_bookings`)

## Quick Preview (No Backend Required)
You can open a static snapshot directly in your browser:
- Open `static_site/index.html` (double-click it)

## Full Setup (Backend)
1. Install dependencies:
```bash
pip install -r requirements.txt
```
2. Copy env file and configure MySQL:
```bash
copy .env.example .env  # Windows
```
Edit `.env` with your MySQL credentials.

3. Initialize database and seed sample data:
```bash
python schema_seed.py
```

4. Run the app:
```bash
python app.py
```

## Default Accounts
- Admin: email `admin@vax.local`, password `admin123`
- Users: `anu@vax.local`, `rahul@vax.local`, `sneha@vax.local`, `arjun@vax.local` with password `user1234`

## Notes
- Database name: `vaccine_system`
- Sample hospitals (Kerala): Lakeshore Hospital – Kochi; KIMS Hospital – Thiruvananthapuram; Baby Memorial Hospital – Kozhikode; Amala Institute – Thrissur; General Hospital – Alappuzha
- Vaccines: Polio, Rabies, COVID-19, Hepatitis B, Typhoid
- Slots: 8 slots across November 2025 (see `schema_seed.py`)
