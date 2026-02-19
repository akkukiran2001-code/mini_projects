import os
import sqlite3
from datetime import date, time
from werkzeug.security import generate_password_hash

DB_FILE = os.path.join(os.path.dirname(__file__), "myproject", "db.sqlite3")


def create_database_if_not_exists():
	# SQLite DB file is created automatically when connecting
	os.makedirs(os.path.dirname(DB_FILE), exist_ok=True)
	with sqlite3.connect(DB_FILE) as conn:
		conn.execute("PRAGMA foreign_keys = ON")


def create_tables():
	with sqlite3.connect(DB_FILE) as conn:
		conn.execute("PRAGMA foreign_keys = ON")
		cur = conn.cursor()

		cur.execute(
			"""
			CREATE TABLE IF NOT EXISTS Users (
				user_id INTEGER PRIMARY KEY AUTOINCREMENT,
				name TEXT NOT NULL,
				email TEXT NOT NULL UNIQUE,
				password TEXT NOT NULL,
				role TEXT NOT NULL DEFAULT 'user'
			)
			"""
		)

		cur.execute(
			"""
			CREATE TABLE IF NOT EXISTS Hospitals (
				hospital_id INTEGER PRIMARY KEY AUTOINCREMENT,
				name TEXT NOT NULL,
				location TEXT NOT NULL
			)
			"""
		)

		cur.execute(
			"""
			CREATE TABLE IF NOT EXISTS Vaccines (
				vaccine_id INTEGER PRIMARY KEY AUTOINCREMENT,
				name TEXT NOT NULL UNIQUE,
				description TEXT,
				image TEXT
			)
			"""
		)

		# Ensure backward-compatible schema upgrades for Vaccines table
		# Add columns if they do not exist already
		cur.execute("PRAGMA table_info(Vaccines)")
		existing_cols = {row[1] for row in cur.fetchall()}
		if "description" not in existing_cols:
			cur.execute("ALTER TABLE Vaccines ADD COLUMN description TEXT")
		if "image" not in existing_cols:
			cur.execute("ALTER TABLE Vaccines ADD COLUMN image TEXT")

		cur.execute(
			"""
			CREATE TABLE IF NOT EXISTS Slots (
				slot_id INTEGER PRIMARY KEY AUTOINCREMENT,
				hospital_id INTEGER NOT NULL,
				vaccine_id INTEGER NOT NULL,
				date TEXT NOT NULL,
				time TEXT NOT NULL,
				available_slots INTEGER NOT NULL DEFAULT 0,
				FOREIGN KEY (hospital_id) REFERENCES Hospitals(hospital_id) ON DELETE CASCADE,
				FOREIGN KEY (vaccine_id) REFERENCES Vaccines(vaccine_id) ON DELETE CASCADE
			)
			"""
		)

		cur.execute(
			"""
			CREATE TABLE IF NOT EXISTS Bookings (
				booking_id INTEGER PRIMARY KEY AUTOINCREMENT,
				user_id INTEGER NOT NULL,
				slot_id INTEGER NOT NULL,
				status TEXT NOT NULL DEFAULT 'booked',
				FOREIGN KEY (user_id) REFERENCES Users(user_id) ON DELETE CASCADE,
				FOREIGN KEY (slot_id) REFERENCES Slots(slot_id) ON DELETE CASCADE
			)
			"""
		)

		conn.commit()


def seed_data():
	with sqlite3.connect(DB_FILE) as conn:
		conn.execute("PRAGMA foreign_keys = ON")
		cur = conn.cursor()

		hospitals = [
			("Lakeshore Hospital", "Kochi"),
			("KIMS Hospital", "Thiruvananthapuram"),
			("Baby Memorial Hospital", "Kozhikode"),
			("Amala Institute", "Thrissur"),
			("General Hospital", "Alappuzha"),
		]
		cur.executemany("INSERT OR IGNORE INTO Hospitals(name, location) VALUES (?, ?)", hospitals)

		vaccines = [("Polio",), ("Rabies",), ("COVID-19",), ("Hepatitis B",), ("Typhoid",)]
		cur.executemany("INSERT OR IGNORE INTO Vaccines(name) VALUES (?)", vaccines)

		users = [
			("Admin", "admin@vax.local", generate_password_hash("admin123"), "admin"),
			("Anu Varma", "anu@vax.local", generate_password_hash("user1234"), "user"),
			("Rahul Menon", "rahul@vax.local", generate_password_hash("user1234"), "user"),
			("Sneha Nair", "sneha@vax.local", generate_password_hash("user1234"), "user"),
			("Arjun Pillai", "arjun@vax.local", generate_password_hash("user1234"), "user"),
		]
		for u in users:
			try:
				cur.execute("INSERT INTO Users(name, email, password, role) VALUES (?, ?, ?, ?)", u)
			except sqlite3.IntegrityError:
				pass

		cur.execute("SELECT hospital_id, name FROM Hospitals")
		hospital_map = {name: hid for (hid, name) in cur.fetchall()}
		cur.execute("SELECT vaccine_id, name FROM Vaccines")
		vaccine_map = {name: vid for (vid, name) in cur.fetchall()}

		slots = [
			(hospital_map["Lakeshore Hospital"], vaccine_map["COVID-19"], "2025-11-03", "10:00:00", 10),
			(hospital_map["Lakeshore Hospital"], vaccine_map["Hepatitis B"], "2025-11-05", "11:30:00", 8),
			(hospital_map["KIMS Hospital"], vaccine_map["Typhoid"], "2025-11-07", "09:30:00", 12),
			(hospital_map["KIMS Hospital"], vaccine_map["Rabies"], "2025-11-10", "14:00:00", 6),
			(hospital_map["Baby Memorial Hospital"], vaccine_map["Polio"], "2025-11-12", "10:15:00", 15),
			(hospital_map["Amala Institute"], vaccine_map["COVID-19"], "2025-11-15", "16:00:00", 10),
			(hospital_map["General Hospital"], vaccine_map["Typhoid"], "2025-11-18", "13:00:00", 5),
			(hospital_map["General Hospital"], vaccine_map["Hepatitis B"], "2025-11-20", "09:00:00", 7),
		]
		for s in slots:
			cur.execute(
				"""
				INSERT INTO Slots(hospital_id, vaccine_id, date, time, available_slots)
				VALUES (?, ?, ?, ?, ?)
				""",
				s,
			)

		cur.execute("SELECT user_id FROM Users WHERE role='user' ORDER BY user_id ASC LIMIT 4")
		user_ids = [row[0] for row in cur.fetchall()]
		cur.execute("SELECT slot_id FROM Slots ORDER BY slot_id ASC LIMIT 5")
		slot_ids = [row[0] for row in cur.fetchall()]

		for i in range(min(5, len(user_ids), len(slot_ids))):
			try:
				cur.execute("INSERT INTO Bookings(user_id, slot_id, status) VALUES (?, ?, 'booked')", (user_ids[i], slot_ids[i]))
				# emulate GREATEST(x-1,0)
				cur.execute("UPDATE Slots SET available_slots = CASE WHEN available_slots - 1 < 0 THEN 0 ELSE available_slots - 1 END WHERE slot_id = ?", (slot_ids[i],))
			except sqlite3.IntegrityError:
				pass

		conn.commit()


if __name__ == "__main__":
	create_database_if_not_exists()
	create_tables()
	seed_data()
	print("Database initialized and seeded.")


