import os
import json
import hashlib
import secrets
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from functools import wraps
from flask import jsonify, Flask, render_template, request, redirect, url_for, flash, session, abort, g
from flask_mail import Mail, Message
from flask_socketio import SocketIO, join_room, emit
from werkzeug.security import generate_password_hash, check_password_hash
from database import get_db, init_db
from seed import seed_demo_data
from recommendation import recommend_ngos

def _env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("FOODBRIDGE_SECRET", "change-this-secret-before-deployment")
app.config["DATABASE"] = os.environ.get("FOODBRIDGE_DATABASE_PATH") or (
    os.path.join("/tmp", "foodbridge.db")
    if os.environ.get("VERCEL")
    else os.path.join(BASE_DIR, "instance", "foodbridge.db")
)

# Gmail SMTP configuration (read strictly from environment variables; never hardcoded).
mail_use_ssl = _env_bool("MAIL_USE_SSL", False)
app.config["MAIL_SERVER"] = os.environ.get("MAIL_SERVER", "smtp.gmail.com")
app.config["MAIL_PORT"] = int(os.environ.get("MAIL_PORT", "465" if mail_use_ssl else "587"))
app.config["MAIL_USE_TLS"] = _env_bool("MAIL_USE_TLS", not mail_use_ssl)
app.config["MAIL_USE_SSL"] = mail_use_ssl
app.config["MAIL_USERNAME"] = os.environ.get("MAIL_USERNAME", "").strip()
app.config["MAIL_PASSWORD"] = os.environ.get("MAIL_PASSWORD", "").strip()
app.config["MAIL_DEFAULT_SENDER"] = (
    os.environ.get("MAIL_DEFAULT_SENDER", "").strip()
    or app.config["MAIL_USERNAME"]
)
app.config["PASSWORD_RESET_EXPIRY_MINUTES"] = 30
app.config["PUBLIC_BASE_URL"] = os.environ.get("FOODBRIDGE_PUBLIC_URL", "").strip().rstrip("/")

mail = Mail(app)
socketio = SocketIO(app, async_mode="threading")

init_db(app)
with app.app_context():
    seed_demo_data(get_db())

def _utc_now():
    return datetime.now(timezone.utc)

def _format_utc(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

def _parse_utc(value):
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)

def _hash_reset_token(raw_token):
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

def mail_configured():
    return bool(
        app.config.get("MAIL_SERVER")
        and app.config.get("MAIL_USERNAME")
        and app.config.get("MAIL_PASSWORD")
        and app.config.get("MAIL_DEFAULT_SENDER")
    )

def current_user():
    if "user_id" not in session:
        return None
    return get_db().execute("SELECT * FROM users WHERE user_id=?", (session["user_id"],)).fetchone()

def unread_notification_count(user_id):
    return get_db().execute(
        "SELECT COUNT(*) FROM notifications WHERE user_id=? AND is_read=0",
        (user_id,)
    ).fetchone()[0]

@app.context_processor
def inject_user():
    user = current_user()
    unread_count = unread_notification_count(user["user_id"]) if user else 0
    return {"current_user": user, "unread_notifications_count": unread_count}

def login_required(role=None):
    def decorator(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            user = current_user()
            if not user:
                flash("Please sign in to continue.", "warning")
                return redirect(url_for("login"))
            if role and user["role"] != role:
                abort(403)
            return fn(*args, **kwargs)
        return wrapped
    return decorator

def notify(user_id, message):
    created_at = _format_utc(_utc_now())
    cur = get_db().execute(
        "INSERT INTO notifications(user_id,notification_message,created_at) VALUES(?,?,?)",
        (user_id, message, created_at)
    )
    pending = getattr(g, "_pending_notifications", None)
    if pending is None:
        pending = []
        g._pending_notifications = pending
    pending.append({
        "user_id": int(user_id),
        "notification_id": cur.lastrowid,
        "notification_message": message,
        "is_read": 0,
        "created_at": created_at,
    })

def clear_pending_notifications():
    g._pending_notifications = []

def emit_pending_notifications():
    pending = getattr(g, "_pending_notifications", None) or []
    g._pending_notifications = []
    for item in pending:
        user_id = item["user_id"]
        payload = {
            "notification_id": item["notification_id"],
            "notification_message": item["notification_message"],
            "is_read": item["is_read"],
            "created_at": item["created_at"],
            "unread_count": unread_notification_count(user_id),
        }
        socketio.emit("new_notification", payload, to=f"user_{user_id}")

def get_reset_token_record(raw_token):
    if not raw_token or len(raw_token) < 20:
        return None, "This password reset link is invalid. Please request a new reset link."
    token_hash = _hash_reset_token(raw_token)
    row = get_db().execute("""
        SELECT t.*, u.email, u.name, u.account_status
        FROM password_reset_tokens t
        JOIN users u ON u.user_id = t.user_id
        WHERE t.token_hash = ?
    """, (token_hash,)).fetchone()
    if not row:
        return None, "This password reset link is invalid. Please request a new reset link."
    if row["used_at"] is not None:
        return None, "This password reset link has already been used. Please request a new reset link."
    if row["account_status"] != "active":
        return None, "This account is currently inactive. Contact the administrator."
    try:
        expires_at = _parse_utc(row["expires_at"])
    except (TypeError, ValueError):
        return None, "This password reset link is invalid. Please request a new reset link."
    if _utc_now() >= expires_at:
        return None, "This password reset link has expired. Reset links are valid for 30 minutes. Please request a new link."
    return row, None

@socketio.on("connect")
def handle_socket_connect():
    user_id = session.get("user_id")
    if not user_id:
        return False
    user = get_db().execute(
        "SELECT user_id, account_status FROM users WHERE user_id=?",
        (user_id,)
    ).fetchone()
    if not user or user["account_status"] != "active":
        return False
    join_room(f"user_{user['user_id']}")
    emit("unread_count", {"unread_count": unread_notification_count(user["user_id"])})

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/geocode-address", methods=["POST"])
def geocode_address():
    """Convert a user-entered address into coordinates for the registration form."""
    payload = request.get_json(silent=True) or {}
    address = (payload.get("address") or "").strip()
    if len(address) < 5:
        return jsonify({"success": False, "message": "Please enter a more complete address."}), 400

    # Nominatim public service: one user-initiated lookup, with an identifying User-Agent.
    query = urllib.parse.urlencode({
        "q": address + ", India",
        "format": "jsonv2",
        "limit": 1
    })
    url = "https://nominatim.openstreetmap.org/search?" + query
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "FoodBridgeStudentProject/1.0 (address lookup)"}
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as response:
            results = json.loads(response.read().decode("utf-8"))
        if not results:
            return jsonify({"success": False, "message": "Address not found. Please add area, city and PIN code."}), 404
        return jsonify({
            "success": True,
            "latitude": results[0]["lat"],
            "longitude": results[0]["lon"],
            "display_name": results[0].get("display_name", "")
        })
    except Exception:
        app.logger.exception("Address geocoding failed")
        return jsonify({"success": False, "message": "Could not find coordinates right now. Please try again or enter coordinates manually."}), 502


@app.route("/reverse-geocode", methods=["POST"])
def reverse_geocode():
    """Convert browser-provided coordinates into a readable address when available."""
    payload = request.get_json(silent=True) or {}
    try:
        latitude = float(payload.get("latitude"))
        longitude = float(payload.get("longitude"))
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise ValueError("Coordinates are out of range")
    except (TypeError, ValueError):
        return jsonify({"success": False, "message": "Valid coordinates are required."}), 400

    query = urllib.parse.urlencode({
        "lat": latitude,
        "lon": longitude,
        "format": "jsonv2"
    })
    url = "https://nominatim.openstreetmap.org/reverse?" + query
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "FoodBridgeStudentProject/1.0 (location lookup)"}
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as response:
            result = json.loads(response.read().decode("utf-8"))
        return jsonify({"success": True, "address": result.get("display_name", "")})
    except Exception:
        app.logger.exception("Reverse geocoding failed")
        return jsonify({"success": False, "message": "Address lookup is unavailable."}), 502


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        db = get_db()
        role = request.form.get("role", "donor")
        if role not in ("donor", "ngo"):
            flash("Choose a valid account type.", "danger")
            return redirect(url_for("register"))
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        phone = request.form.get("phone", "").strip()
        if not name or not email or len(password) < 8:
            flash("Enter your name, valid email and a password of at least 8 characters.", "danger")
            return redirect(url_for("register"))
        try:
            cur = db.execute(
                "INSERT INTO users(name,email,phone,password_hash,role) VALUES(?,?,?,?,?)",
                (name, email, phone, generate_password_hash(password), role)
            )
            uid = cur.lastrowid
            if role == "donor":
                db.execute("""
                    INSERT INTO donor_profiles(user_id,address,area,latitude,longitude)
                    VALUES(?,?,?,?,?)
                """, (uid, request.form.get("address"), request.form.get("area"),
                      request.form.get("latitude") or None, request.form.get("longitude") or None))
            else:
                db.execute("""
                    INSERT INTO ngo_profiles
                    (user_id,ngo_name,description,address,area,latitude,longitude,beneficiary_count,
                     accepted_food_types,food_preferences,receiving_start_time,receiving_end_time)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                """, (uid, request.form.get("ngo_name", name), request.form.get("description", ""),
                      request.form.get("address"), request.form.get("area"),
                      request.form.get("latitude") or None, request.form.get("longitude") or None,
                      request.form.get("beneficiary_count") or 0,
                      request.form.get("accepted_food_types", "Vegetarian"),
                      request.form.get("food_preferences", ""),
                      request.form.get("receiving_start_time", "09:00"),
                      request.form.get("receiving_end_time", "19:00")))
            db.commit()
            flash("Account created. NGO accounts must be verified by an admin before receiving requests." if role == "ngo" else "Account created. Please sign in.", "success")
            return redirect(url_for("login"))
        except Exception:
            db.rollback()
            flash("That email address may already be registered. Please try another.", "danger")
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = get_db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            if user["account_status"] != "active":
                flash("This account is currently inactive. Contact the administrator.", "danger")
                return redirect(url_for("login"))
            session.clear()
            session["user_id"] = user["user_id"]
            flash("Welcome back!", "success")
            return redirect(url_for({"donor":"donor_dashboard","ngo":"ngo_dashboard","admin":"admin_dashboard"}[user["role"]]))
        flash("Email or password is incorrect.", "danger")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("You have signed out.", "success")
    return redirect(url_for("index"))

@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        if not email or "@" not in email:
            flash("Please enter a valid registered email address.", "danger")
            return render_template("forgot_password.html", mail_ready=mail_configured()), 400

        # Check SMTP configuration before looking up the email so we never pretend
        # an email was sent and never reveal whether an account exists.
        if not mail_configured():
            flash(
                "Password reset email delivery is not configured yet. Please set the "
                "MAIL_USERNAME and MAIL_PASSWORD (Gmail App Password) environment variables "
                "and restart the server.",
                "warning"
            )
            return render_template("forgot_password.html", mail_ready=False), 503

        generic_message = (
            "If an account with that email address exists, a password reset link has been sent. "
            "Please check your inbox (and spam folder). The link expires in 30 minutes."
        )
        db = get_db()
        user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user and user["account_status"] == "active":
            raw_token = secrets.token_urlsafe(32)
            token_hash = _hash_reset_token(raw_token)
            now = _utc_now()
            now_str = _format_utc(now)
            expires_str = _format_utc(now + timedelta(minutes=app.config["PASSWORD_RESET_EXPIRY_MINUTES"]))
            if app.config["PUBLIC_BASE_URL"]:
                reset_link = f"{app.config['PUBLIC_BASE_URL']}{url_for('reset_password', token=raw_token)}"
            else:
                reset_link = url_for("reset_password", token=raw_token, _external=True)

            try:
                from markupsafe import escape as html_escape
                safe_name = html_escape(user["name"])
                db.execute("BEGIN IMMEDIATE")
                db.execute(
                    "UPDATE password_reset_tokens SET used_at=? WHERE user_id=? AND used_at IS NULL",
                    (now_str, user["user_id"])
                )
                db.execute(
                    "INSERT INTO password_reset_tokens(user_id, token_hash, expires_at) VALUES(?,?,?)",
                    (user["user_id"], token_hash, expires_str)
                )
                msg = Message(
                    subject="FoodBridge - Password Reset Request",
                    recipients=[user["email"]],
                    body=(
                        f"Hello {user['name']},\n\n"
                        "We received a request to reset your FoodBridge password.\n"
                        "Use the link below to set a new password (valid for 30 minutes, single use):\n\n"
                        f"{reset_link}\n\n"
                        "If you did not request this password reset, you can safely ignore this email.\n\n"
                        "- FoodBridge Team"
                    ),
                    html=(
                        f"<p>Hello {safe_name},</p>"
                        "<p>We received a request to reset your FoodBridge password.</p>"
                        f"<p><a href=\"{reset_link}\" style=\"display:inline-block;padding:10px 18px;"
                        "background:#174d37;color:#ffffff;text-decoration:none;border-radius:8px;"
                        "font-weight:bold;\">Reset Password</a></p>"
                        "<p>Or copy and paste this link into your browser:<br>"
                        f"<a href=\"{reset_link}\">{reset_link}</a></p>"
                        "<p>This link will expire in <strong>30 minutes</strong> and can only be used once.</p>"
                        "<p>If you did not request this password reset, you can safely ignore this email.</p>"
                        "<p>— FoodBridge Team</p>"
                    )
                )
                mail.send(msg)
                db.commit()
            except Exception:
                db.rollback()
                app.logger.error("Failed to send password reset email via SMTP.")
                flash(
                    "Unable to send the password reset email right now. "
                    "Please verify your SMTP configuration and Gmail App Password, then try again.",
                    "danger"
                )
                return render_template("forgot_password.html", mail_ready=mail_configured()), 502

        flash(generic_message, "success")
        return redirect(url_for("login"))

    return render_template("forgot_password.html", mail_ready=mail_configured())

@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    token_row, token_error = get_reset_token_record(token)
    if not token_row:
        return render_template("reset_password.html", valid_token=False, token_error=token_error), 400

    if request.method == "POST":
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_password", "")
        if len(new_password) < 8:
            flash("Password must be at least 8 characters long.", "danger")
            return render_template("reset_password.html", valid_token=True, token=token), 400
        if new_password != confirm_password:
            flash("New Password and Confirm Password do not match.", "danger")
            return render_template("reset_password.html", valid_token=True, token=token), 400

        db = get_db()
        now_str = _format_utc(_utc_now())
        try:
            db.execute("BEGIN IMMEDIATE")
            current_row, current_error = get_reset_token_record(token)
            if not current_row:
                db.rollback()
                return render_template("reset_password.html", valid_token=False, token_error=current_error), 400

            updated = db.execute(
                "UPDATE password_reset_tokens SET used_at=? WHERE token_id=? AND used_at IS NULL",
                (now_str, current_row["token_id"])
            )
            if updated.rowcount != 1:
                db.rollback()
                return render_template(
                    "reset_password.html",
                    valid_token=False,
                    token_error="This password reset link has already been used. Please request a new reset link."
                ), 400

            db.execute(
                "UPDATE password_reset_tokens SET used_at=? WHERE user_id=? AND used_at IS NULL",
                (now_str, current_row["user_id"])
            )
            db.execute(
                "UPDATE users SET password_hash=? WHERE user_id=?",
                (generate_password_hash(new_password), current_row["user_id"])
            )
            db.commit()
        except Exception:
            db.rollback()
            app.logger.exception("Unable to reset password")
            flash("Could not reset your password right now. Please try again.", "danger")
            return render_template("reset_password.html", valid_token=True, token=token), 500

        flash("Password Reset Successful. Please sign in with your new password.", "success")
        return redirect(url_for("login"))

    return render_template("reset_password.html", valid_token=True, token=token)

@app.route("/api/notifications")
@login_required()
def api_notifications():
    user_id = session["user_id"]
    rows = get_db().execute("""
        SELECT notification_id, notification_message, is_read, created_at
        FROM notifications
        WHERE user_id=?
        ORDER BY notification_id DESC
        LIMIT 50
    """, (user_id,)).fetchall()
    return jsonify({
        "notifications": [dict(row) for row in rows],
        "unread_count": unread_notification_count(user_id),
    })

@app.route("/api/notifications/<int:notification_id>/read", methods=["POST"])
@login_required()
def api_mark_notification_read(notification_id):
    user_id = session["user_id"]
    db = get_db()
    db.execute(
        "UPDATE notifications SET is_read=1 WHERE notification_id=? AND user_id=?",
        (notification_id, user_id)
    )
    db.commit()
    return jsonify({
        "success": True,
        "unread_count": unread_notification_count(user_id),
    })

@app.route("/api/notifications/read-all", methods=["POST"])
@login_required()
def api_mark_all_notifications_read():
    user_id = session["user_id"]
    db = get_db()
    db.execute(
        "UPDATE notifications SET is_read=1 WHERE user_id=? AND is_read=0",
        (user_id,)
    )
    db.commit()
    return jsonify({"success": True, "unread_count": 0})

@app.route("/donor")
@login_required("donor")
def donor_dashboard():
    user = current_user()
    db = get_db()
    donations = db.execute("""
        SELECT d.*, (SELECT COUNT(*) FROM food_requests r WHERE r.donation_id=d.donation_id) AS request_count
        FROM donations d WHERE d.donor_id=? ORDER BY d.created_at DESC
    """, (user["user_id"],)).fetchall()
    stats = {
        "active": sum(1 for d in donations if d["donation_status"] == "Available"),
        "total": len(donations),
        "completed": sum(1 for d in donations if d["donation_status"] == "Completed")
    }
    return render_template("donor_dashboard.html", donations=donations, stats=stats)

@app.route("/donation/new", methods=["GET", "POST"])
@login_required("donor")
def new_donation():
    if request.method == "POST":
        db = get_db()
        qty = request.form.get("available_quantity", type=int)
        declaration_accepted = request.form.get("donor_declaration") == "yes"
        if not qty or qty < 1:
            flash("Please enter a valid available quantity.", "danger")
            return redirect(url_for("new_donation"))
        if not declaration_accepted:
            flash("You must read and agree to the Food Safety Declaration before submitting a donation.", "danger")
            return redirect(url_for("new_donation"))
        accepted_at = _format_utc(_utc_now())
        db.execute("""
            INSERT INTO donations
            (donor_id,food_name,food_category,food_type,description,available_quantity,quantity_unit,
             donation_date,preparation_datetime,preferred_collection_time,collection_deadline,
             address,area,latitude,longitude,storage_information,additional_instructions,
             donor_declaration,donor_declaration_accepted_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?)
        """, (session["user_id"], request.form.get("food_name"), request.form.get("food_category"),
              request.form.get("food_type"), request.form.get("description"), qty,
              request.form.get("quantity_unit"), request.form.get("donation_date"),
              request.form.get("preparation_datetime"), request.form.get("preferred_collection_time"),
              request.form.get("collection_deadline"), request.form.get("address"),
              request.form.get("area"), request.form.get("latitude") or None,
              request.form.get("longitude") or None, request.form.get("storage_information"),
              request.form.get("additional_instructions"), accepted_at))
        db.commit()
        donation_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
        flash("Donation published. Here are suitable NGO recommendations.", "success")
        return redirect(url_for("donation_recommendations", donation_id=donation_id))
    return render_template("donation_form.html")

@app.route("/donation/<int:donation_id>/recommendations")
@login_required("donor")
def donation_recommendations(donation_id):
    db = get_db()
    donation = db.execute("SELECT * FROM donations WHERE donation_id=? AND donor_id=?",
                          (donation_id, session["user_id"])).fetchone()
    if not donation:
        abort(404)
    ngos = db.execute("""
        SELECT n.*,u.name,u.email FROM ngo_profiles n
        JOIN users u ON u.user_id=n.user_id
        WHERE n.verification_status='verified' AND n.availability_status='available'
          AND u.account_status='active'
    """).fetchall()
    matches = recommend_ngos(donation, ngos)
    return render_template("recommendations.html", donation=donation, matches=matches)

@app.route("/ngo")
@login_required("ngo")
def ngo_dashboard():
    db = get_db()
    user = current_user()
    profile = db.execute("SELECT * FROM ngo_profiles WHERE user_id=?", (user["user_id"],)).fetchone()
    donations = db.execute("""
        SELECT d.*,u.name AS donor_name FROM donations d
        JOIN users u ON u.user_id=d.donor_id
        WHERE d.donation_status='Available' ORDER BY d.created_at DESC
    """).fetchall()
    requests = db.execute("""
        SELECT r.*,d.food_name,d.quantity_unit,d.area FROM food_requests r
        JOIN donations d ON d.donation_id=r.donation_id
        WHERE r.ngo_id=? ORDER BY r.created_at DESC
    """, (profile["ngo_id"],)).fetchall()
    return render_template("ngo_dashboard.html", profile=profile, donations=donations, requests=requests)

@app.route("/donation/<int:donation_id>/request-to-ngo/<int:ngo_id>", methods=["POST"])
@login_required("donor")
def donor_request_donation(donation_id, ngo_id):
    """Allow the donor who owns a listing to send a request to one recommended NGO."""
    db = get_db()
    donation = db.execute(
        "SELECT * FROM donations WHERE donation_id=? AND donor_id=?",
        (donation_id, session["user_id"])
    ).fetchone()
    if not donation:
        abort(404)

    ngo = db.execute("""
        SELECT n.*, u.account_status FROM ngo_profiles n
        JOIN users u ON u.user_id=n.user_id
        WHERE n.ngo_id=?
    """, (ngo_id,)).fetchone()
    if (not ngo or ngo["verification_status"] != "verified"
            or ngo["availability_status"] != "available"
            or ngo["account_status"] != "active"):
        flash("This NGO is not currently eligible to receive donation requests.", "warning")
        return redirect(url_for("donation_recommendations", donation_id=donation_id))

    qty = request.form.get("requested_quantity", type=int)
    if not qty or qty < 1 or qty > donation["available_quantity"]:
        flash("Please enter a valid quantity within the available donation amount.", "danger")
        return redirect(url_for("donation_recommendations", donation_id=donation_id))

    try:
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute(
            "SELECT request_id FROM food_requests WHERE donation_id=? AND ngo_id=?",
            (donation_id, ngo_id)
        ).fetchone()
        if existing:
            db.rollback()
            clear_pending_notifications()
            flash("You have already sent a request to this NGO for this donation.", "warning")
            return redirect(url_for("donation_recommendations", donation_id=donation_id))

        db.execute("""
            INSERT INTO food_requests(donation_id, ngo_id, requested_quantity, request_message)
            VALUES(?,?,?,?)
        """, (donation_id, ngo_id, qty, request.form.get("request_message", "")))
        notify(ngo["user_id"],
               f"A donor has offered {qty} {donation['quantity_unit']} of {donation['food_name']} to {ngo['ngo_name']}. Please review the request.")
        db.commit()
        emit_pending_notifications()
        flash(f"Your donation request was sent to {ngo['ngo_name']}.", "success")
    except Exception:
        db.rollback()
        clear_pending_notifications()
        app.logger.exception("Unable to create donor-to-NGO request")
        flash("The request could not be sent. Please try again.", "danger")

    return redirect(url_for("donor_dashboard"))


@app.route("/donation/<int:donation_id>/request", methods=["POST"])
@login_required("ngo")
def request_donation(donation_id):
    db = get_db()
    profile = db.execute("SELECT * FROM ngo_profiles WHERE user_id=?", (session["user_id"],)).fetchone()
    if profile["verification_status"] != "verified":
        flash("Your NGO must be verified by an administrator before requesting food.", "warning")
        return redirect(url_for("ngo_dashboard"))
    qty = request.form.get("requested_quantity", type=int)
    db.execute("BEGIN IMMEDIATE")
    donation = db.execute("SELECT * FROM donations WHERE donation_id=?", (donation_id,)).fetchone()
    if not donation or donation["donation_status"] != "Available" or not qty or qty < 1:
        db.rollback()
        flash("This donation is unavailable or the quantity is invalid.", "danger")
        return redirect(url_for("ngo_dashboard"))
    already = db.execute("""
        SELECT COALESCE(SUM(CASE WHEN request_status IN ('Pending','Accepted') THEN
        CASE WHEN request_status='Accepted' THEN approved_quantity ELSE requested_quantity END ELSE 0 END),0) AS total
        FROM food_requests WHERE donation_id=?
    """, (donation_id,)).fetchone()["total"]
    if qty + already > donation["available_quantity"]:
        db.rollback()
        flash("Requested quantity exceeds the remaining unallocated quantity.", "danger")
        return redirect(url_for("ngo_dashboard"))
    try:
        db.execute("""
            INSERT INTO food_requests(donation_id,ngo_id,requested_quantity,request_message)
            VALUES(?,?,?,?)
        """, (donation_id, profile["ngo_id"], qty, request.form.get("request_message")))
        notify(donation["donor_id"], f"{profile['ngo_name']} requested {qty} {donation['quantity_unit']} of {donation['food_name']}.")
        db.commit()
        emit_pending_notifications()
        flash("Donation request sent to the donor.", "success")
    except Exception:
        db.rollback()
        clear_pending_notifications()
        flash("You may already have requested this donation.", "warning")
    return redirect(url_for("ngo_dashboard"))

@app.route("/request/<int:request_id>/<action>", methods=["POST"])
@login_required("ngo")
def update_request(request_id, action):
    if action not in ("accept", "reject", "complete"):
        abort(404)
    db = get_db()
    profile = db.execute("SELECT * FROM ngo_profiles WHERE user_id=?", (session["user_id"],)).fetchone()
    db.execute("BEGIN IMMEDIATE")
    row = db.execute("""
        SELECT r.*,d.available_quantity,d.donation_id,d.donor_id,d.food_name
        FROM food_requests r JOIN donations d ON d.donation_id=r.donation_id
        WHERE r.request_id=? AND r.ngo_id=?
    """, (request_id, profile["ngo_id"])).fetchone()
    if not row:
        db.rollback()
        abort(404)
    if action == "accept" and row["request_status"] == "Pending":
        allocated = db.execute("""
            SELECT COALESCE(SUM(approved_quantity),0) AS total FROM food_requests
            WHERE donation_id=? AND request_status='Accepted'
        """, (row["donation_id"],)).fetchone()["total"]
        if allocated + row["requested_quantity"] > row["available_quantity"]:
            db.rollback()
            flash("Not enough unallocated quantity remains. Please contact the donor.", "danger")
            return redirect(url_for("ngo_dashboard"))
        updated = db.execute(
            "UPDATE food_requests SET request_status='Accepted',approved_quantity=?,updated_at=CURRENT_TIMESTAMP "
            "WHERE request_id=? AND request_status='Pending'",
            (row["requested_quantity"], request_id)
        )
        if updated.rowcount != 1:
            db.rollback()
            flash("This request cannot be changed from its current status.", "warning")
            return redirect(url_for("ngo_dashboard"))
        notify(row["donor_id"], f"Your donation request for {row['food_name']} was accepted by {profile['ngo_name']}.")
    elif action == "reject" and row["request_status"] == "Pending":
        updated = db.execute(
            "UPDATE food_requests SET request_status='Rejected',updated_at=CURRENT_TIMESTAMP "
            "WHERE request_id=? AND request_status='Pending'",
            (request_id,)
        )
        if updated.rowcount != 1:
            db.rollback()
            flash("This request cannot be changed from its current status.", "warning")
            return redirect(url_for("ngo_dashboard"))
        notify(row["donor_id"], f"Your donation request for {row['food_name']} was rejected by {profile['ngo_name']}.")
    elif action == "complete" and row["request_status"] == "Accepted":
        updated = db.execute(
            "UPDATE food_requests SET request_status='Completed',updated_at=CURRENT_TIMESTAMP "
            "WHERE request_id=? AND request_status='Accepted'",
            (request_id,)
        )
        if updated.rowcount != 1:
            db.rollback()
            flash("This request cannot be changed from its current status.", "warning")
            return redirect(url_for("ngo_dashboard"))
        notify(row["donor_id"], f"Receipt of {row['food_name']} was confirmed by {profile['ngo_name']}.")
    else:
        db.rollback()
        flash("This request cannot be changed from its current status.", "warning")
        return redirect(url_for("ngo_dashboard"))
    db.commit()
    emit_pending_notifications()
    flash("Request updated.", "success")
    return redirect(url_for("ngo_dashboard"))

@app.route("/admin")
@login_required("admin")
def admin_dashboard():
    db = get_db()
    counts = {
        "donors": db.execute("SELECT COUNT(*) FROM users WHERE role='donor'").fetchone()[0],
        "ngos": db.execute("SELECT COUNT(*) FROM ngo_profiles").fetchone()[0],
        "pending_ngos": db.execute("SELECT COUNT(*) FROM ngo_profiles WHERE verification_status='pending'").fetchone()[0],
        "donations": db.execute("SELECT COUNT(*) FROM donations").fetchone()[0],
        "available": db.execute("SELECT COUNT(*) FROM donations WHERE donation_status='Available'").fetchone()[0],
        "requests": db.execute("SELECT COUNT(*) FROM food_requests").fetchone()[0],
        "completed": db.execute("SELECT COUNT(*) FROM food_requests WHERE request_status='Completed'").fetchone()[0]
    }
    ngos = db.execute("""
        SELECT n.*,u.name,u.email FROM ngo_profiles n JOIN users u ON u.user_id=n.user_id
        ORDER BY n.verification_status,n.ngo_name
    """).fetchall()
    donations = db.execute("""
        SELECT d.*,u.name AS donor_name FROM donations d JOIN users u ON u.user_id=d.donor_id
        ORDER BY d.created_at DESC
    """).fetchall()
    requests = db.execute("""
        SELECT r.*,d.food_name,n.ngo_name FROM food_requests r
        JOIN donations d ON d.donation_id=r.donation_id
        JOIN ngo_profiles n ON n.ngo_id=r.ngo_id ORDER BY r.created_at DESC
    """).fetchall()
    return render_template("admin_dashboard.html", counts=counts, ngos=ngos, donations=donations, requests=requests)

@app.route("/admin/ngo/<int:ngo_id>/<action>", methods=["POST"])
@login_required("admin")
def verify_ngo(ngo_id, action):
    if action not in ("approve", "reject"):
        abort(404)
    status = "verified" if action == "approve" else "rejected"
    db = get_db()
    ngo = db.execute("SELECT * FROM ngo_profiles WHERE ngo_id=?", (ngo_id,)).fetchone()
    if not ngo:
        abort(404)
    db.execute("UPDATE ngo_profiles SET verification_status=? WHERE ngo_id=?", (status, ngo_id))
    notify(ngo["user_id"], f"Your NGO verification status is now {status}.")
    db.commit()
    emit_pending_notifications()
    flash(f"NGO {status}.", "success")
    return redirect(url_for("admin_dashboard"))

@app.errorhandler(403)
def forbidden(_error):
    return render_template("base_error.html", code=403, message="You do not have permission to view this page."), 403

@app.errorhandler(404)
def not_found(_error):
    return render_template("base_error.html", code=404, message="The requested page could not be found."), 404

if __name__ == "__main__":
    socketio.run(app, host="127.0.0.1", port=5000, debug=True, allow_unsafe_werkzeug=True)
