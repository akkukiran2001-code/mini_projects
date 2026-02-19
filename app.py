import os
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from dotenv import load_dotenv
from db import fetch_all, fetch_one, execute
from schema_seed import create_database_if_not_exists, create_tables
from datetime import datetime

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-secret")
app.config["UPLOAD_FOLDER"] = os.path.join(os.path.dirname(__file__), "static", "uploads")
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

# Flask 3: before_first_request removed; guard init in before_request
_db_initialized = False


@app.before_request
def _ensure_db():
	global _db_initialized
	if not _db_initialized:
		try:
			create_database_if_not_exists()
			create_tables()
			_db_initialized = True
		except Exception as e:
			print("[DB_INIT_ERROR]", e)


def login_required(role: str | None = None):
	def decorator(view_func):
		@wraps(view_func)
		def wrapped(*args, **kwargs):
			if "user_id" not in session:
				return redirect(url_for("login"))
			if role and session.get("role") != role:
				return redirect(url_for("admin_home" if session.get("role") == "admin" else "user_home"))
			return view_func(*args, **kwargs)
		return wrapped
	return decorator


@app.route("/health")
def health():
	try:
		row = fetch_one("SELECT 1 AS ok")
		return {"status": "ok", "db": bool(row and row.get("ok") == 1)}, 200
	except Exception as e:
		print("[HEALTH_ERROR]", e)
		return {"status": "error", "message": "DB not reachable"}, 500


@app.route("/")
def index():
	if session.get("role") == "admin":
		return redirect(url_for("admin_home"))
	if session.get("role") == "user":
		return redirect(url_for("user_home"))
	return render_template("index.html")


@app.route("/register", methods=["GET", "POST"])
def register():
	if request.method == "POST":
		name = request.form.get("name", "").strip()
		email = request.form.get("email", "").strip().lower()
		password = request.form.get("password", "")
		if not name or not email or not password:
			flash("All fields are required", "error")
			return render_template("register.html")
		if len(password) < 6:
			flash("Password must be at least 6 characters", "error")
			return render_template("register.html")
		if "@" not in email or "." not in email:
			flash("Invalid email format", "error")
			return render_template("register.html")
		try:
			existing = fetch_one("SELECT user_id FROM Users WHERE email=?", (email,))
			if existing:
				flash("Email already registered. Please log in.", "error")
				return render_template("register.html")
			hashed = generate_password_hash(password)
			user_id = execute(
				"INSERT INTO Users(name, email, password, role) VALUES (?,?,?,'user')",
				(name, email, hashed),
			)
			session["user_id"] = user_id
			session["name"] = name
			session["role"] = "user"
			return redirect(url_for("user_home"))
		except Exception as e:
			print("[REGISTER_ERROR]", e)
			flash("Registration failed. Please ensure the database is initialized and reachable.", "error")
			return render_template("register.html")
	return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
	if request.method == "POST":
		email = request.form.get("email", "").strip().lower()
		password = request.form.get("password", "")
		user = fetch_one("SELECT * FROM Users WHERE email= ?", (email,))
		if user and check_password_hash(user["password"], password):
			session["user_id"] = user["user_id"]
			session["name"] = user["name"]
			session["role"] = user["role"]
			return redirect(url_for("admin_home" if user["role"] == "admin" else "user_home"))
		flash("Invalid credentials", "error")
	return render_template("login.html")


@app.route("/admin_login", methods=["GET", "POST"])
def admin_login():
	if request.method == "POST":
		email = request.form.get("email", "").strip().lower()
		password = request.form.get("password", "")
		if email == "admin@keralavaccine.com" and password == "kerala health":
			session["admin"] = True
			session["user_id"] = 1  # Set a dummy user_id for admin
			session["name"] = "Admin"
			session["role"] = "admin"
			flash("Admin login successful", "success")
			return redirect(url_for("admin_home"))
		flash("Invalid admin credentials", "error")
	return render_template("admin_login.html")


@app.route("/logout")
def logout():
	session.clear()
	return redirect(url_for("login"))


@app.route("/admin_home")
@login_required(role="admin")
def admin_home():
	return render_template("admin_home.html")


@app.route("/admin_logout")
def admin_logout():
	session.clear()
	flash("Logged out", "success")
	return redirect(url_for("admin_login"))


@app.route("/user_home")
@login_required(role="user")
def user_home():
	q = request.args.get("q", "").strip()

	base_sql = (
		"""
		SELECT s.slot_id, h.name AS hospital, h.location, v.name AS vaccine, v.vaccine_id as vaccine_id, s.date, s.time, s.available_slots
		FROM Slots s
		JOIN Hospitals h ON s.hospital_id = h.hospital_id
		JOIN Vaccines v ON s.vaccine_id = v.vaccine_id
		WHERE s.available_slots > 0 AND s.date >= DATE('now')
		"""
	)
	params = []

	if q:
		base_sql += " AND (LOWER(h.location) LIKE LOWER(?) OR LOWER(v.name) LIKE LOWER(?) OR LOWER(h.name) LIKE LOWER(?))"
		params.extend([f"%{q}%", f"%{q}%", f"%{q}%"])

	base_sql += " ORDER BY s.date, s.time"

	slots = fetch_all(base_sql, tuple(params))
	return render_template("user_home.html", slots=slots, q=q)


@app.route("/vaccine/<int:vaccine_id>")
def vaccine_detail(vaccine_id):
	vaccine = fetch_one("SELECT * FROM Vaccines WHERE vaccine_id = ?", (vaccine_id,))
	if not vaccine:
		flash("Vaccine not found", "error")
		return redirect(url_for("user_home"))
	return render_template("vaccine_detail.html", vaccine=vaccine)


@app.route("/book/<int:slot_id>")
@login_required(role="user")
def book(slot_id: int):
    slot = fetch_one(
        """
        SELECT slot_id, available_slots, date FROM Slots WHERE slot_id=?
        """,
        (slot_id,),
    )
    if not slot or slot["available_slots"] <= 0:
        flash("Slot not available", "error")
        return redirect(url_for("user_home"))
    # Check that slot date is today or future
    slot_date = datetime.strptime(slot["date"], "%Y-%m-%d").date()
    today = datetime.now().date()
    if slot_date < today:
        flash("Cannot book a slot for a past date", "error")
        return redirect(url_for("user_home"))
    execute("INSERT INTO Bookings(user_id, slot_id, status) VALUES (?,?,'booked')", (session["user_id"], slot_id))
    execute("UPDATE Slots SET available_slots = CASE WHEN available_slots - 1 < 0 THEN 0 ELSE available_slots - 1 END WHERE slot_id=?", (slot_id,))
    flash("Booking confirmed", "success")
    return redirect(url_for("view_bookings"))


@app.route("/view_bookings")
@login_required()
def view_bookings():
	user_id = session.get("user_id")
	bookings = fetch_all(
		"""
		SELECT b.booking_id, b.status, h.name AS hospital, h.location, v.name AS vaccine, s.date, s.time
		FROM Bookings b
		JOIN Slots s ON b.slot_id = s.slot_id
		JOIN Hospitals h ON s.hospital_id = h.hospital_id
		JOIN Vaccines v ON s.vaccine_id = v.vaccine_id
		WHERE b.user_id = ?
		ORDER BY s.date DESC, s.time DESC
		""",
		(user_id,),
	)
	today = datetime.now().date().strftime("%Y-%m-%d")
	return render_template("bookings.html", bookings=bookings, today=today)


@app.route("/cancel_booking/<int:booking_id>", methods=["POST"])
@login_required(role="user")
def cancel_booking(booking_id: int):
	# Ensure the booking belongs to the logged-in user and is currently booked
	booking = fetch_one(
		"""
		SELECT b.booking_id, b.user_id, b.slot_id, b.status, s.date AS slot_date
		FROM Bookings b
		JOIN Slots s ON b.slot_id = s.slot_id
		WHERE b.booking_id = ? AND b.user_id = ?
		""",
		(booking_id, session.get("user_id")),
	)
	if not booking:
		flash("Booking not found", "error")
		return redirect(url_for("view_bookings"))

	if booking["status"].lower() != "booked":
		flash("Only booked reservations can be cancelled", "error")
		return redirect(url_for("view_bookings"))

	# Check if the booking date is before today
	slot_date = datetime.strptime(booking["slot_date"], "%Y-%m-%d").date()
	today = datetime.now().date()
	if slot_date < today:
		flash("Past bookings cannot be cancelled.", "error")
		return redirect(url_for("view_bookings"))

	# Mark as cancelled and free one slot back
	execute("UPDATE Bookings SET status='cancelled' WHERE booking_id=?", (booking_id,))
	execute(
		"UPDATE Slots SET available_slots = available_slots + 1 WHERE slot_id=?",
		(booking["slot_id"],),
	)
	flash("Booking cancelled", "success")
	return redirect(url_for("view_bookings"))


# Hospital Management Routes
@app.route("/manage_hospitals")
@login_required(role="admin")
def manage_hospitals():
	hospitals = fetch_all("SELECT * FROM Hospitals ORDER BY name")
	return render_template("manage_hospitals.html", hospitals=hospitals)


@app.route("/add_hospital", methods=["GET", "POST"])
@login_required(role="admin")
def add_hospital():
	if request.method == "POST":
		name = request.form.get("name", "").strip()
		location = request.form.get("location", "").strip()
		
		if not name or not location:
			flash("Both name and location are required", "error")
			return redirect(url_for("manage_hospitals"))
		
		try:
			# Check if hospital with same name already exists
			existing = fetch_one("SELECT hospital_id FROM Hospitals WHERE name=?", (name,))
			if existing:
				flash("Hospital with this name already exists", "error")
				return redirect(url_for("manage_hospitals"))
			
			execute("INSERT INTO Hospitals(name, location) VALUES (?, ?)", (name, location))
			flash("Hospital added successfully", "success")
		except Exception as e:
			print("[ADD_HOSPITAL_ERROR]", e)
			flash("Failed to add hospital", "error")
		
		return redirect(url_for("manage_hospitals"))
	
	return redirect(url_for("manage_hospitals"))


@app.route("/edit_hospital/<int:hospital_id>", methods=["GET", "POST"])
@login_required(role="admin")
def edit_hospital(hospital_id):
	hospital = fetch_one("SELECT * FROM Hospitals WHERE hospital_id=?", (hospital_id,))
	if not hospital:
		flash("Hospital not found", "error")
		return redirect(url_for("manage_hospitals"))
	
	if request.method == "POST":
		name = request.form.get("name", "").strip()
		location = request.form.get("location", "").strip()
		
		if not name or not location:
			flash("Both name and location are required", "error")
			return redirect(url_for("manage_hospitals"))
		
		try:
			# Check if another hospital with same name already exists
			existing = fetch_one("SELECT hospital_id FROM Hospitals WHERE name=? AND hospital_id != ?", (name, hospital_id))
			if existing:
				flash("Hospital with this name already exists", "error")
				return redirect(url_for("manage_hospitals"))
			
			execute("UPDATE Hospitals SET name=?, location=? WHERE hospital_id=?", (name, location, hospital_id))
			flash("Hospital updated successfully", "success")
		except Exception as e:
			print("[EDIT_HOSPITAL_ERROR]", e)
			flash("Failed to update hospital", "error")
		
		return redirect(url_for("manage_hospitals"))
	
	return render_template("edit_hospital.html", hospital=hospital)


@app.route("/delete_hospital/<int:hospital_id>")
@login_required(role="admin")
def delete_hospital(hospital_id):
	hospital = fetch_one("SELECT * FROM Hospitals WHERE hospital_id=?", (hospital_id,))
	if not hospital:
		flash("Hospital not found", "error")
		return redirect(url_for("manage_hospitals"))
	
	try:
		# Check if hospital has any slots
		slots = fetch_all("SELECT slot_id FROM Slots WHERE hospital_id=?", (hospital_id,))
		if slots:
			flash(f"Cannot delete hospital '{hospital['name']}' as it has {len(slots)} slot(s) assigned", "error")
			return redirect(url_for("manage_hospitals"))
		
		execute("DELETE FROM Hospitals WHERE hospital_id=?", (hospital_id,))
		flash("Hospital deleted successfully", "success")
	except Exception as e:
		print("[DELETE_HOSPITAL_ERROR]", e)
		flash("Failed to delete hospital", "error")
	
	return redirect(url_for("manage_hospitals"))


# Vaccine Management Routes
@app.route("/manage_vaccines")
@login_required(role="admin")
def manage_vaccines():
	vaccines = fetch_all("SELECT * FROM Vaccines ORDER BY name")
	return render_template("manage_vaccines.html", vaccines=vaccines)


@app.route("/add_vaccine", methods=["POST"])
@login_required(role="admin")
def add_vaccine():
	name = request.form.get("name", "").strip()
	description = request.form.get("description", "").strip()
	image_file = request.files.get("image")

	if not name:
		flash("Vaccine name is required", "error")
		return redirect(url_for("manage_vaccines"))

	# Check duplicate name
	existing = fetch_one("SELECT vaccine_id FROM Vaccines WHERE name=?", (name,))
	if existing:
		flash("Vaccine with this name already exists", "error")
		return redirect(url_for("manage_vaccines"))

	image_path = None
	if image_file and image_file.filename:
		filename = secure_filename(image_file.filename)
		save_path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
		# avoid overwriting by appending a number if exists
		base, ext = os.path.splitext(filename)
		counter = 1
		while os.path.exists(save_path):
			filename = f"{base}_{counter}{ext}"
			save_path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
			counter += 1
		image_file.save(save_path)
		image_path = f"uploads/{filename}"

	try:
		execute("INSERT INTO Vaccines(name, description, image) VALUES (?,?,?)", (name, description, image_path))
		flash("Vaccine added successfully", "success")
	except Exception as e:
		print("[ADD_VACCINE_ERROR]", e)
		flash("Failed to add vaccine", "error")

	return redirect(url_for("manage_vaccines"))


@app.route("/edit_vaccine/<int:vaccine_id>", methods=["GET", "POST"])
@login_required(role="admin")
def edit_vaccine(vaccine_id):
	vaccine = fetch_one("SELECT * FROM Vaccines WHERE vaccine_id=?", (vaccine_id,))
	if not vaccine:
		flash("Vaccine not found", "error")
		return redirect(url_for("manage_vaccines"))

	if request.method == "POST":
		name = request.form.get("name", "").strip()
		description = request.form.get("description", "").strip()
		image_file = request.files.get("image")

		if not name:
			flash("Vaccine name is required", "error")
			return redirect(url_for("manage_vaccines"))

		# enforce unique name across other records
		existing = fetch_one("SELECT vaccine_id FROM Vaccines WHERE name=? AND vaccine_id != ?", (name, vaccine_id))
		if existing:
			flash("Another vaccine with this name already exists", "error")
			return redirect(url_for("manage_vaccines"))

		image_path = vaccine.get("image")
		if image_file and image_file.filename:
			filename = secure_filename(image_file.filename)
			save_path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
			base, ext = os.path.splitext(filename)
			counter = 1
			while os.path.exists(save_path):
				filename = f"{base}_{counter}{ext}"
				save_path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
				counter += 1
			image_file.save(save_path)
			image_path = f"uploads/{filename}"

		try:
			execute("UPDATE Vaccines SET name=?, description=?, image=? WHERE vaccine_id=?", (name, description, image_path, vaccine_id))
			flash("Vaccine updated successfully", "success")
		except Exception as e:
			print("[EDIT_VACCINE_ERROR]", e)
			flash("Failed to update vaccine", "error")

		return redirect(url_for("manage_vaccines"))

	return render_template("edit_vaccine.html", vaccine=vaccine)


@app.route("/delete_vaccine/<int:vaccine_id>")
@login_required(role="admin")
def delete_vaccine(vaccine_id):
	vaccine = fetch_one("SELECT * FROM Vaccines WHERE vaccine_id=?", (vaccine_id,))
	if not vaccine:
		flash("Vaccine not found", "error")
		return redirect(url_for("manage_vaccines"))

	# Prevent delete if referenced in Slots
	slots = fetch_all("SELECT slot_id FROM Slots WHERE vaccine_id=?", (vaccine_id,))
	if slots:
		flash("Cannot delete vaccine as it is used by existing slots", "error")
		return redirect(url_for("manage_vaccines"))

	try:
		execute("DELETE FROM Vaccines WHERE vaccine_id=?", (vaccine_id,))
		flash("Vaccine deleted successfully", "success")
	except Exception as e:
		print("[DELETE_VACCINE_ERROR]", e)
		flash("Failed to delete vaccine", "error")

	return redirect(url_for("manage_vaccines"))


# Slot Management Routes
@app.route("/manage_slots")
@login_required(role="admin")
def manage_slots():
	# List all slots with joined names for display
	slots = fetch_all(
		"""
		SELECT s.slot_id, s.date, s.time, s.available_slots,
		       h.hospital_id, h.name AS hospital_name,
		       v.vaccine_id, v.name AS vaccine_name
		FROM Slots s
		JOIN Hospitals h ON s.hospital_id = h.hospital_id
		JOIN Vaccines v ON s.vaccine_id = v.vaccine_id
		ORDER BY s.date, s.time
		"""
	)
	hospitals = fetch_all("SELECT hospital_id, name FROM Hospitals ORDER BY name")
	vaccines = fetch_all("SELECT vaccine_id, name FROM Vaccines ORDER BY name")
	return render_template("manage_slots.html", slots=slots, hospitals=hospitals, vaccines=vaccines)


@app.route("/add_slot", methods=["POST"])
@login_required(role="admin")
def add_slot():
	try:
		hospital_id = int(request.form.get("hospital_id", "0"))
		vaccine_id = int(request.form.get("vaccine_id", "0"))
		date_val = request.form.get("date", "").strip()
		time_val = request.form.get("time", "").strip()
		available = request.form.get("available_slots", "").strip()
		available_slots = int(available) if available.isdigit() else -1
		
		if not hospital_id or not vaccine_id or not date_val or not time_val or available_slots < 0:
			flash("All fields are required and available slots must be non-negative", "error")
			return redirect(url_for("manage_slots"))

		# Check if the slot date is today or in the future
		slot_date_obj = datetime.strptime(date_val, "%Y-%m-%d").date()
		today = datetime.now().date()
		if slot_date_obj < today:
			flash("Slot date cannot be before today", "error")
			return redirect(url_for("manage_slots"))

		# Ensure foreign keys exist
		h = fetch_one("SELECT hospital_id FROM Hospitals WHERE hospital_id=?", (hospital_id,))
		v = fetch_one("SELECT vaccine_id FROM Vaccines WHERE vaccine_id=?", (vaccine_id,))
		if not h or not v:
			flash("Invalid hospital or vaccine selection", "error")
			return redirect(url_for("manage_slots"))

		execute(
			"INSERT INTO Slots(hospital_id, vaccine_id, date, time, available_slots) VALUES (?,?,?,?,?)",
			(hospital_id, vaccine_id, date_val, time_val, available_slots),
		)
		flash("Slot added successfully", "success")
	except Exception as e:
		print("[ADD_SLOT_ERROR]", e)
		flash("Failed to add slot", "error")
	return redirect(url_for("manage_slots"))


@app.route("/edit_slot/<int:slot_id>", methods=["GET", "POST"])
@login_required(role="admin")
def edit_slot(slot_id: int):
	slot = fetch_one("SELECT * FROM Slots WHERE slot_id=?", (slot_id,))
	if not slot:
		flash("Slot not found", "error")
		return redirect(url_for("manage_slots"))

	if request.method == "POST":
		try:
			hospital_id = int(request.form.get("hospital_id", "0"))
			vaccine_id = int(request.form.get("vaccine_id", "0"))
			date_val = request.form.get("date", "").strip()
			time_val = request.form.get("time", "").strip()
			available = request.form.get("available_slots", "").strip()
			available_slots = int(available) if available.isdigit() else -1

			if not hospital_id or not vaccine_id or not date_val or not time_val or available_slots < 0:
				flash("All fields are required and available slots must be non-negative", "error")
				return redirect(url_for("manage_slots"))

			# Ensure foreign keys exist
			h = fetch_one("SELECT hospital_id FROM Hospitals WHERE hospital_id=?", (hospital_id,))
			v = fetch_one("SELECT vaccine_id FROM Vaccines WHERE vaccine_id=?", (vaccine_id,))
			if not h or not v:
				flash("Invalid hospital or vaccine selection", "error")
				return redirect(url_for("manage_slots"))

			execute(
				"UPDATE Slots SET hospital_id=?, vaccine_id=?, date=?, time=?, available_slots=? WHERE slot_id=?",
				(hospital_id, vaccine_id, date_val, time_val, available_slots, slot_id),
			)
			flash("Slot updated successfully", "success")
		except Exception as e:
			print("[EDIT_SLOT_ERROR]", e)
			flash("Failed to update slot", "error")
		return redirect(url_for("manage_slots"))

	# GET: render edit form
	hospitals = fetch_all("SELECT hospital_id, name FROM Hospitals ORDER BY name")
	vaccines = fetch_all("SELECT vaccine_id, name FROM Vaccines ORDER BY name")
	return render_template("edit_slot.html", slot=slot, hospitals=hospitals, vaccines=vaccines)


@app.route("/delete_slot/<int:slot_id>")
@login_required(role="admin")
def delete_slot(slot_id: int):
	slot = fetch_one("SELECT slot_id FROM Slots WHERE slot_id=?", (slot_id,))
	if not slot:
		flash("Slot not found", "error")
		return redirect(url_for("manage_slots"))

	try:
		execute("DELETE FROM Slots WHERE slot_id=?", (slot_id,))
		flash("Slot deleted successfully", "success")
	except Exception as e:
		print("[DELETE_SLOT_ERROR]", e)
		flash("Failed to delete slot", "error")
	return redirect(url_for("manage_slots"))


# Admin: View all bookings
@app.route("/view_all_bookings")
@login_required(role="admin")
def view_all_bookings():
	rows = fetch_all(
		"""
		SELECT 
			b.booking_id,
			u.name AS user_name,
			h.name AS hospital_name,
			v.name AS vaccine_name,
			s.date,
			s.time,
			b.status
		FROM Bookings b
		JOIN Users u ON b.user_id = u.user_id
		JOIN Slots s ON b.slot_id = s.slot_id
		JOIN Hospitals h ON s.hospital_id = h.hospital_id
		JOIN Vaccines v ON s.vaccine_id = v.vaccine_id
		ORDER BY s.date DESC, s.time DESC
		"""
	)
	return render_template("view_all_bookings.html", bookings=rows)


# Admin: Generate Reports
@app.route("/admin_reports", methods=["GET", "POST"])
@login_required(role="admin")
def admin_reports():
	from datetime import datetime, timedelta
	
	# Get filter parameters
	period = request.args.get("period", "day")  # day, week, month, year
	filter_date = request.args.get("filter_date", "")
	filter_day = request.args.get("filter_day", "")
	filter_month = request.args.get("filter_month", "")
	filter_year = request.args.get("filter_year", "")
	
	# Calculate date range based on period
	today = datetime.now().date()
	start_date = None
	end_date = None
	date_label = ""
	
	if period == "day":
		if filter_date:
			start_date = datetime.strptime(filter_date, "%Y-%m-%d").date()
			end_date = start_date
			date_label = f"Day: {start_date.strftime('%B %d, %Y')}"
		else:
			start_date = today
			end_date = today
			date_label = f"Today: {today.strftime('%B %d, %Y')}"
	elif period == "week":
		if filter_date:
			start_date = datetime.strptime(filter_date, "%Y-%m-%d").date()
			# Get Monday of that week
			days_since_monday = start_date.weekday()
			start_date = start_date - timedelta(days=days_since_monday)
			end_date = start_date + timedelta(days=6)
			date_label = f"Week: {start_date.strftime('%B %d')} - {end_date.strftime('%B %d, %Y')}"
		else:
			# Current week
			days_since_monday = today.weekday()
			start_date = today - timedelta(days=days_since_monday)
			end_date = start_date + timedelta(days=6)
			date_label = f"This Week: {start_date.strftime('%B %d')} - {end_date.strftime('%B %d, %Y')}"
	elif period == "month":
		if filter_month and filter_year:
			year = int(filter_year)
			month = int(filter_month)
			start_date = datetime(year, month, 1).date()
			# Get last day of month
			if month == 12:
				end_date = datetime(year + 1, 1, 1).date() - timedelta(days=1)
			else:
				end_date = datetime(year, month + 1, 1).date() - timedelta(days=1)
			date_label = f"Month: {start_date.strftime('%B %Y')}"
		else:
			# Current month
			start_date = today.replace(day=1)
			if today.month == 12:
				end_date = datetime(today.year + 1, 1, 1).date() - timedelta(days=1)
			else:
				end_date = datetime(today.year, today.month + 1, 1).date() - timedelta(days=1)
			date_label = f"This Month: {start_date.strftime('%B %Y')}"
	elif period == "year":
		if filter_year:
			year = int(filter_year)
			start_date = datetime(year, 1, 1).date()
			end_date = datetime(year, 12, 31).date()
			date_label = f"Year: {year}"
		else:
			# Current year
			start_date = datetime(today.year, 1, 1).date()
			end_date = datetime(today.year, 12, 31).date()
			date_label = f"This Year: {today.year}"
	
	# Build WHERE clause for date filtering
	date_where = "WHERE s.date >= ? AND s.date <= ?"
	params = [start_date.strftime("%Y-%m-%d"), end_date.strftime("%Y-%m-%d")]
	
	# Overall Statistics
	stats = fetch_one(
		f"""
		SELECT 
			COUNT(*) AS total_bookings,
			SUM(CASE WHEN b.status = 'booked' THEN 1 ELSE 0 END) AS booked_count,
			SUM(CASE WHEN b.status = 'cancelled' THEN 1 ELSE 0 END) AS cancelled_count,
			COUNT(DISTINCT b.user_id) AS unique_users,
			COUNT(DISTINCT s.hospital_id) AS hospitals_count,
			COUNT(DISTINCT s.vaccine_id) AS vaccines_count
		FROM Bookings b
		JOIN Slots s ON b.slot_id = s.slot_id
		{date_where}
		""",
		tuple(params)
	)
	
	# Bookings by Hospital
	bookings_by_hospital = fetch_all(
		f"""
		SELECT 
			h.name AS hospital_name,
			h.location,
			COUNT(*) AS total_bookings,
			SUM(CASE WHEN b.status = 'booked' THEN 1 ELSE 0 END) AS booked,
			SUM(CASE WHEN b.status = 'cancelled' THEN 1 ELSE 0 END) AS cancelled
		FROM Bookings b
		JOIN Slots s ON b.slot_id = s.slot_id
		JOIN Hospitals h ON s.hospital_id = h.hospital_id
		{date_where}
		GROUP BY h.hospital_id, h.name, h.location
		ORDER BY total_bookings DESC
		""",
		tuple(params)
	)
	
	# Bookings by Vaccine
	bookings_by_vaccine = fetch_all(
		f"""
		SELECT 
			v.name AS vaccine_name,
			COUNT(*) AS total_bookings,
			SUM(CASE WHEN b.status = 'booked' THEN 1 ELSE 0 END) AS booked,
			SUM(CASE WHEN b.status = 'cancelled' THEN 1 ELSE 0 END) AS cancelled
		FROM Bookings b
		JOIN Slots s ON b.slot_id = s.slot_id
		JOIN Vaccines v ON s.vaccine_id = v.vaccine_id
		{date_where}
		GROUP BY v.vaccine_id, v.name
		ORDER BY total_bookings DESC
		""",
		tuple(params)
	)
	
	# Bookings by Status
	bookings_by_status = fetch_all(
		f"""
		SELECT 
			b.status,
			COUNT(*) AS count
		FROM Bookings b
		JOIN Slots s ON b.slot_id = s.slot_id
		{date_where}
		GROUP BY b.status
		ORDER BY count DESC
		""",
		tuple(params)
	)
	
	# Daily breakdown (for week/month/year views)
	daily_breakdown = []
	if period in ["week", "month", "year"]:
		daily_breakdown = fetch_all(
			f"""
			SELECT 
				s.date,
				COUNT(*) AS total_bookings,
				SUM(CASE WHEN b.status = 'booked' THEN 1 ELSE 0 END) AS booked
			FROM Bookings b
			JOIN Slots s ON b.slot_id = s.slot_id
			{date_where}
			GROUP BY s.date
			ORDER BY s.date
			""",
			tuple(params)
		)
	
	# Get current year and month for dropdowns
	current_year = today.year
	years = list(range(current_year - 5, current_year + 2))
	months = [
		(1, "January"), (2, "February"), (3, "March"), (4, "April"),
		(5, "May"), (6, "June"), (7, "July"), (8, "August"),
		(9, "September"), (10, "October"), (11, "November"), (12, "December")
	]
	
	return render_template(
		"admin_reports.html",
		period=period,
		filter_date=filter_date,
		filter_day=filter_day,
		filter_month=filter_month,
		filter_year=filter_year,
		date_label=date_label,
		stats=stats or {},
		bookings_by_hospital=bookings_by_hospital,
		bookings_by_vaccine=bookings_by_vaccine,
		bookings_by_status=bookings_by_status,
		daily_breakdown=daily_breakdown,
		years=years,
		months=months,
		start_date=start_date,
		end_date=end_date
	)


if __name__ == "__main__":
	app.run(debug=True)

