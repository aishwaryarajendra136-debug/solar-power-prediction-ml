from flask import Flask, render_template, request, redirect, session
import joblib
import json
from datetime import datetime
import smtplib
from email.mime.text import MIMEText

app = Flask(__name__)
app.secret_key = "secret123"

model = joblib.load("model.pkl")
scaler = joblib.load("scaler.pkl")

accuracy = 0.92


# ─────────────────────────────────────────
#  FILE HELPERS
# ─────────────────────────────────────────

def load_bookings():
    try:
        with open("bookings.json", "r") as f:
            return json.load(f)
    except:
        return []

def save_bookings(data):
    with open("bookings.json", "w") as f:
        json.dump(data, f)

def load_predictions():
    try:
        with open("predictions.json", "r") as f:
            return json.load(f)
    except:
        return []

def save_predictions(data):
    with open("predictions.json", "w") as f:
        json.dump(data, f)

def load_feedback():
    try:
        with open("feedback.json", "r") as f:
            return json.load(f)
    except:
        return []

def save_feedback(data):
    with open("feedback.json", "w") as f:
        json.dump(data, f)

def load_users():
    users = []
    try:
        with open("users.txt", "r") as f:
            for line in f:
                line = line.strip()
                if line:
                    parts = line.split(",")
                    users.append({"username": parts[0], "password": parts[1] if len(parts) > 1 else ""})
    except:
        pass
    return users



# ─────────────────────────────────────────
#  HOME
# ─────────────────────────────────────────

@app.route("/")
def home():
    return render_template("home.html")

# ─────────────────────────────────────────
#  LOGIN
# ─────────────────────────────────────────

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        session["user"] = request.form["username"]
        all_bookings = load_bookings()
        for b in all_bookings:
            if b["name"] == request.form["username"]:
                session["user_email"] = b["email"]
                break
        return redirect("/dashboard")
    return render_template("login.html")

# ─────────────────────────────────────────
#  SIGNUP
# ─────────────────────────────────────────

@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        with open("users.txt", "a") as f:
            f.write(f"{username},{password}\n")
        return redirect("/login")
    return render_template("signup.html")

# ─────────────────────────────────────────
#  USER DASHBOARD
# ─────────────────────────────────────────

@app.route("/dashboard")
def dashboard():
    if "user" not in session:
        return redirect("/login")

    all_preds = load_predictions()

    # 🔥 Step 1: Convert everything to dict safely
    fixed_preds = []
    for p in all_preds:
        if isinstance(p, str):
            try:
                p = json.loads(p)
            except:
                continue  # skip bad data
        fixed_preds.append(p)

    # 🔥 Step 2: Filter user data
    user_preds = [p for p in fixed_preds if p.get("user") == session["user"]]

    # 🔥 Step 3: Get last prediction
    last = user_preds[-1] if user_preds else None

    return render_template(
        "dashboard.html",
        user=session["user"],
        count=len(user_preds),
        last=last["output"] if last else None,
        inputs=last if last else None,
        acc=accuracy
    )

# ─────────────────────────────────────────
#  BOOKING
# ─────────────────────────────────────────

@app.route('/book', methods=['GET', 'POST'])
def book():
    success = False
    if request.method == 'POST':
        all_bookings = load_bookings()
        booking = {
            'id': len(all_bookings) + 1,
            'name': request.form['name'],
            'email': request.form['email'],
            'location': request.form['location'],
            'capacity': request.form['capacity'],
            'status': 'Pending'
        }
        all_bookings.append(booking)
        save_bookings(all_bookings)
        session['user_email'] = request.form['email']
        success = True
    return render_template('booking.html', success=success)

# ─────────────────────────────────────────
#  ADMIN LOGIN
# ─────────────────────────────────────────

@app.route('/admin_login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        if username == "admin" and password == "admin123":
            session['admin'] = True
            return redirect('/admin')
        else:
            return "❌ Wrong Admin Credentials"
    return render_template('admin_login.html')

# ─────────────────────────────────────────
#  ADMIN PANEL  ← main change is here
# ─────────────────────────────────────────

@app.route('/admin')
def admin():
    if 'admin' not in session:
        return redirect('/admin_login')

    bookings     = load_bookings()
    predictions  = load_predictions()
    users        = load_users()
    feedbacks    = load_feedback()

    # Dashboard counts
    total_bookings   = len(bookings)
    approved_count   = len([b for b in bookings if b['status'] == 'Approved'])
    rejected_count   = len([b for b in bookings if b['status'] == 'Rejected'])
    pending_count    = len([b for b in bookings if b['status'] == 'Pending'])
    total_predictions = len(predictions)

    return render_template(
        'admin.html',
        bookings=bookings,
        predictions=predictions,
        users=users,
        feedbacks=feedbacks,
        total_bookings=total_bookings,
        approved_count=approved_count,
        rejected_count=rejected_count,
        pending_count=pending_count,
        total_predictions=total_predictions
    )

# ─────────────────────────────────────────
#  ADMIN LOGOUT
# ─────────────────────────────────────────

@app.route('/admin_logout')
def admin_logout():
    session.pop('admin', None)
    return redirect('/admin_login')

# ─────────────────────────────────────────
#  PREDICTION PAGE
# ─────────────────────────────────────────

@app.route("/prediction")
def prediction():
    if "user" not in session:
        return redirect("/login")
    return render_template("prediction.html")

# ─────────────────────────────────────────
#  PREDICT RESULT  ← saves prediction now
# ─────────────────────────────────────────
@app.route('/predict', methods=['POST'])
def predict():
    try:
        # 1. Get data from request (ensure names match your frontend)
        data = request.get_json()
        ambient = float(data.get('ambient'))
        module = float(data.get('module'))
        irradiation = float(data.get('irradiation'))

        # 2. DEBUG PRINTING (Move them here!)
        print(f"DEBUG - Raw Input: [[{ambient}, {module}, {irradiation}]]")
        
        # 3. Transform and Predict
        input_data = scaler.transform([[ambient, module, irradiation]])  
        
        print(f"DEBUG - Scaled Input: {input_data}") # Check if this changes!
        
        result = model.predict(input_data)[0]  
        output = round(float(result), 2)  

        # ... rest of your code (saving to JSON) ...
        
        return {"result": output}

    except Exception as e:
        print(f"ERROR: {str(e)}") # Always good to print errors to terminal
        return {"error": str(e)}, 400

# ─────────────────────────────────────────
#  RESULT PAGE
# ─────────────────────────────────────────

@app.route("/result")
def result():
    if "result" not in session:
        return redirect("/prediction")
    return render_template("result.html", result=session["result"])

# ─────────────────────────────────────────
#  STATUS PAGE
# ─────────────────────────────────────────

@app.route("/status")
def status():
    bookings   = load_bookings()
    user_email = session.get("user_email")
    user_bookings = [b for b in bookings if b["email"] == user_email]
    return render_template("status.html", bookings=user_bookings)

# ─────────────────────────────────────────
#  STATUS UPDATE
# ─────────────────────────────────────────

@app.route("/update_status/<int:id>/<action>")
def update_status(id, action):
    bookings = load_bookings()
    for b in bookings:
        if b["id"] == id:
            if action == "approve":
                b["status"] = "Approved"
            elif action == "reject":
                b["status"] = "Rejected"
    save_bookings(bookings)
    return redirect("/admin")

# ─────────────────────────────────────────
#  ABOUT
# ─────────────────────────────────────────

@app.route("/about")
def about():
    return render_template("about.html")

# ─────────────────────────────────────────
#  HELP  ← saves feedback now
# ─────────────────────────────────────────

@app.route("/help", methods=["GET", "POST"])
def help_page():
    msg = ""
    if request.method == "POST":
        data = {
            "name": request.form.get("name"),
            "email": request.form.get("email"),
            "issue": request.form.get("issue"),
            "datetime": datetime.now().strftime("%b %d, %Y %H:%M"),
            "read": False
        }

        save_feedback(data)   # ✅ correct

        msg = "✅ We will reach you out soon!"

    return render_template("help.html", message=msg)

# ─────────────────────────────────────────
#Save feedback
#___________________________________________

def save_feedback(data):
    try:
        with open("feedback.json", "r") as f:
            feedbacks = json.load(f)
    except:
        feedbacks = []

    data["id"] = len(feedbacks) + 1
    feedbacks.append(data)

    with open("feedback.json", "w") as f:
        json.dump(feedbacks, f)
#_____________________________________
#  MARK FEEDBACK READ
#______________________________________
@app.route("/mark_read/<int:id>")
def mark_read(id):
    feedbacks = load_feedback()

    for f in feedbacks:
        if f["id"] == id:
            f["read"] = True   # ✅ mark as read

    # SAVE BACK FULL LIST
    with open("feedback.json", "w") as file:
        json.dump(feedbacks, file)

    return redirect("/admin#feedback")


# ─────────────────────────────────────────
#  LOGOUT
# ─────────────────────────────────────────

@app.route("/logout")
def logout():
    session.pop("user", None)
    return redirect("/")

# ─────────────────────────────────────────
#  RUN
# ─────────────────────────────────────────

if __name__ == "__main__":
    app.run(debug=True)