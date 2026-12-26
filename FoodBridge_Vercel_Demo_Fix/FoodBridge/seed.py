from werkzeug.security import generate_password_hash

DEMO_NGOS = [
    ("Anand Ashrama", "Jayanagar", 12.9250, 77.5838, 85, "Vegetarian",
     "Vegetarian meals breakfast rice food for senior citizens", "09:00", "20:00"),
    ("Helping Hands Foundation", "Basavanagudi", 12.9406, 77.5680, 120, "Both",
     "Meals fruits snacks vegetarian non vegetarian food for families", "10:00", "19:00"),
    ("Sahana Seva Trust", "JP Nagar", 12.9077, 77.5850, 65, "Vegetarian",
     "Breakfast meals idli chapati rice vegetarian food", "08:00", "18:00"),
    ("Namma Oota Centre", "Banashankari", 12.9255, 77.5640, 95, "Both",
     "Cooked meals fruits packaged food for community beneficiaries", "09:00", "21:00"),
    ("Karuna Welfare Home", "BTM Layout", 12.9166, 77.6101, 50, "Vegetarian",
     "Fresh vegetarian meals fruits and breakfast", "08:30", "17:30"),
]

def seed_demo_data(db):
    admin = db.execute("SELECT user_id FROM users WHERE email=?", ("admin@foodbridge.demo",)).fetchone()
    if not admin:
        db.execute(
            "INSERT INTO users(name,email,phone,password_hash,role) VALUES(?,?,?,?,?)",
            ("FoodBridge Admin", "admin@foodbridge.demo", "9000000000",
             generate_password_hash("Admin@123"), "admin")
        )

    donor = db.execute("SELECT user_id FROM users WHERE email=?", ("donor@foodbridge.demo",)).fetchone()
    if not donor:
        cur = db.execute(
            "INSERT INTO users(name,email,phone,password_hash,role) VALUES(?,?,?,?,?) RETURNING user_id",
            ("Demo Donor", "donor@foodbridge.demo", "9000000001",
             generate_password_hash("Donor@123"), "donor")
        )
        donor_uid = cur.fetchone()["user_id"]
        db.execute(
            "INSERT INTO donor_profiles(user_id,address,area,latitude,longitude) VALUES(?,?,?,?,?)",
            (donor_uid, "Jayanagar, Bengaluru", "Jayanagar", 12.9250, 77.5838)
        )

    for item in DEMO_NGOS:
        name, area, lat, lon, beneficiaries, accepted, prefs, start, end = item
        email = "demo." + name.lower().replace(" ", "").replace("&", "") + "@foodbridge.demo"
        exists = db.execute("SELECT user_id FROM users WHERE email=?", (email,)).fetchone()
        if exists:
            continue
        cur = db.execute(
            "INSERT INTO users(name,email,phone,password_hash,role) VALUES(?,?,?,?,?) RETURNING user_id",
            (name, email, "9000000010", generate_password_hash("Ngo@123"), "ngo")
        )
        ngo_uid = cur.fetchone()["user_id"]
        db.execute("""
            INSERT INTO ngo_profiles
            (user_id,ngo_name,description,address,area,latitude,longitude,beneficiary_count,
             accepted_food_types,food_preferences,receiving_start_time,receiving_end_time,
             verification_status)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (ngo_uid, name, prefs, area + ", Bengaluru", area, lat, lon,
              beneficiaries, accepted, prefs, start, end, "verified"))

    count = db.execute("SELECT COUNT(*) AS n FROM donations").fetchone()["n"]
    if count == 0:
        donor_id = db.execute("SELECT user_id FROM users WHERE email='donor@foodbridge.demo'").fetchone()["user_id"]
        db.execute("""
            INSERT INTO donations
            (donor_id,food_name,food_category,food_type,description,available_quantity,quantity_unit,
             preferred_collection_time,address,area,latitude,longitude,storage_information,donor_declaration)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,1)
        """, (donor_id, "Vegetable pulao", "Meals", "Vegetarian",
              "Freshly prepared rice meal, packed in individual portions.", 45, "packets",
              "Today, 6:00 PM", "Jayanagar, Bengaluru", "Jayanagar", 12.9250, 77.5838,
              "Kept covered in food-safe containers"))
        db.execute("""
            INSERT INTO donations
            (donor_id,food_name,food_category,food_type,description,available_quantity,quantity_unit,
             preferred_collection_time,address,area,latitude,longitude,storage_information,donor_declaration)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,1)
        """, (donor_id, "Fruit boxes", "Fruits", "Vegetarian",
              "Assorted seasonal fruits, ready for collection.", 25, "boxes",
              "Today, 5:00 PM", "Banashankari, Bengaluru", "Banashankari", 12.9255, 77.5640,
              "Stored in clean boxes"))
    db.commit()
