# FoodBridge

AI-Based Surplus Food Donation Management System

## Technology
- Python + Flask
- SQLite
- HTML, CSS, Bootstrap-style responsive custom CSS, JavaScript
- Scikit-learn TF-IDF + cosine similarity
- Haversine distance

## 1. Setup (Windows PowerShell)

```powershell
cd FoodBridge
py -3.10 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

If PowerShell blocks activation, run this once in the current terminal:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1
```

Open `http://127.0.0.1:5000`.

## 2. Demo accounts

The database is created automatically on the first run.

| Role | Email | Password |
|---|---|---|
| Admin | admin@foodbridge.demo | Admin@123 |
| Donor | donor@foodbridge.demo | Donor@123 |
| Verified NGO | ngo@foodbridge.demo | Ngo@123 |

Change demo passwords before any real deployment.

## 3. Folder structure

```text
FoodBridge/
├── app.py
├── database.py
├── recommendation.py
├── seed.py
├── requirements.txt
├── README.md
├── instance/
│   └── foodbridge.db       # created automatically
├── templates/
│   ├── base.html
│   ├── index.html
│   ├── login.html
│   ├── register.html
│   ├── donor_dashboard.html
│   ├── donation_form.html
│   ├── recommendations.html
│   ├── ngo_dashboard.html
│   └── admin_dashboard.html
└── static/
    ├── css/style.css
    └── js/app.js
```

## 4. Current implementation

- Donor, NGO and admin registration/login with hashed passwords.
- Role-based pages and session protection.
- Donors can create food listings and see their donation history.
- NGOs can browse donations and submit quantity requests.
- NGO approval/rejection of requests with quantity checks.
- Admin can verify NGOs and monitor donations and requests.
- AI-based NGO ranking combines food-profile text similarity, food-type compatibility, availability and approximate Haversine distance.
- Sample NGOs and demo accounts are seeded once.

## 5. Important notes

- Sample NGOs are fictional demonstration records, not real organisations.
- Distance is straight-line approximate distance, not road distance or travel time.
- The AI score is a recommendation score based on profile text similarity and suitability rules. It is not a trained model using historical donation outcomes.
- Food safety is not automatically certified. Donors provide preparation and storage details; receiving organisations must review them.
- This is a student-project starter. Before public deployment, add CSRF protection, rate limiting, email verification, production secret management, HTTPS, backups and stronger audit controls.

## 6. Added Features

1. **Forgot Password (Email Reset Link)**
   - Click **Forgot Password?** on the sign-in page (`/forgot-password`).
   - Sends a single-use, randomly generated reset link via Gmail SMTP (`Flask-Mail`) that expires after 30 minutes.
   - Only the SHA-256 hash of each reset token is stored in the `password_reset_tokens` table.
   - Same response message is shown whether or not the email is registered.
   - Set environment variables before starting the app (never hardcode credentials):

   **Windows PowerShell:**
   ```powershell
   $env:MAIL_USERNAME="yourgmail@gmail.com"
   $env:MAIL_PASSWORD="your-16-char-app-password"
   $env:MAIL_DEFAULT_SENDER="yourgmail@gmail.com"
   # Optional:
   # $env:MAIL_SERVER="smtp.gmail.com"
   # $env:MAIL_PORT="587"
   # $env:MAIL_USE_TLS="true"
   # $env:FOODBRIDGE_PUBLIC_URL="http://127.0.0.1:5000"
   python app.py
   ```

   **Linux / macOS (bash):**
   ```bash
   export MAIL_USERNAME="yourgmail@gmail.com"
   export MAIL_PASSWORD="your-16-char-app-password"
   export MAIL_DEFAULT_SENDER="yourgmail@gmail.com"
   python app.py
   ```

   **How to generate a Gmail App Password:**
   1. Open your Google Account → **Security**.
   2. Enable **2-Step Verification** (required for App Passwords).
   3. Search for **App passwords** in Google Account settings.
   4. Create a new app password (e.g., name it `FoodBridge`).
   5. Copy the 16-character password (no spaces) into `MAIL_PASSWORD`.

2. **Real-Time Notifications (Flask-SocketIO)**
   - Reuses the existing `notifications` table and `notify()` helper.
   - Each authenticated user joins a private server-verified room (`user_<id>`).
   - Real-time notifications (toast + notification bell badge count + dropdown list) fire when a donor sends a request to an NGO, and when an NGO accepts, rejects, or confirms receipt of food.
   - Notifications persist in SQLite for offline users and remain visible after logout/login.
   - Supports marking individual notifications or all notifications as read.

3. **Food Safety Declaration**
   - Mandatory declaration panel added to `/donation/new` with all five required confirmation statements and an unchecked checkbox (`"I agree to the Food Safety Declaration."`).
   - Enforced on both frontend (HTML5 + JavaScript) and backend (`donor_declaration == "yes"`).
   - Stored against the donation in `donations.donor_declaration` (1) and `donations.donor_declaration_accepted_at` (UTC timestamp).

4. **Show/Hide Password Eye Icon**
   - Added independent show/hide password eye toggle buttons to every password input: Sign in, Registration, and Reset Password (New Password and Confirm Password).

