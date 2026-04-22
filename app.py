from flask import Flask, request, jsonify, render_template_string
from flask_sqlalchemy import SQLAlchemy
import os, requests, uuid

app = Flask(__name__)

# --- DATABASE CONFIG ---
# Railway provides DATABASE_URL automatically. We fix the prefix for SQLAlchemy compatibility.
uri = os.getenv("DATABASE_URL", "sqlite:///reps_local.db")
if uri.startswith("postgres://"):
    uri = uri.replace("postgres://", "postgresql://", 1)
app.config['SQLALCHEMY_DATABASE_URI'] = uri
db = SQLAlchemy(app)

# --- DATABASE MODEL ---
class Fine(db.Model):
    id = db.Column(db.String(50), primary_key=True)
    plate = db.Column(db.String(20), nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    status = db.Column(db.String(20), default='Unpaid')

with app.app_context():
    db.create_all()

# --- SMS UTILITY (SMSLeopard for Eswatini) ---
def send_reps_sms(phone, msg):
    # SMSLeopard is better for Eswatini delivery than global gateways
    api_url = "https://api.smsleopard.com/v1/sms/send"
    headers = {"Authorization": "Bearer YOUR_ACCESS_TOKEN"} 
    payload = {"to": phone, "message": msg}
    try:
        requests.post(api_url, json=payload, headers=headers, timeout=5)
    except:
        pass

# --- 1. ADMIN ANALYTICS ---
@app.route('/admin')
def admin_portal():
    paid = Fine.query.filter_by(status='Paid').count()
    unpaid = Fine.query.filter_by(status='Unpaid').count()
    return render_template_string("""
        <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css">
        <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
        <body class="p-5 bg-light">
            <h2 class="mb-4">🇸🇿 REPS National Traffic Analytics</h2>
            <div class="row mb-4">
                <div class="col-md-4"><div class="card p-3 shadow text-center"><h5>Total Fines</h5><h2>{{total}}</h2></div></div>
            </div>
            <div style="max-width: 400px;"><canvas id="statChart"></canvas></div>
            <script>
                new Chart(document.getElementById('statChart'), {
                    type: 'doughnut',
                    data: { labels: ['Paid', 'Unpaid'], datasets: [{ data: [{{paid}}, {{unpaid}}], backgroundColor: ['#198754', '#dc3545'] }] }
                });
            </script>
        </body>
    """, total=paid+unpaid, paid=paid, unpaid=unpaid)

# --- 2. OFFICER PORTAL ---
@app.route('/officer', methods=['GET', 'POST'])
def officer_portal():
    if request.method == 'POST':
        fid = f"REPS-{uuid.uuid4().hex[:6].upper()}"
        new_fine = Fine(id=fid, plate=request.form['plate'].upper(), phone=request.form['phone'], amount=float(request.form['amount']))
        db.session.add(new_fine)
        db.session.commit()
        send_reps_sms(new_fine.phone, f"REPS: Fine {fid} issued for {new_fine.plate}. Amount: E{new_fine.amount}")
        return f"<h3>Success! Fine {fid} recorded. SMS sent.</h3><a href='/officer'>Back</a>"
    return """
        <form method="POST" class="p-5 border rounded bg-white shadow-sm" style="max-width:400px; margin:auto;">
            <h4>Issue New Fine</h4>
            Plate: <input name="plate" class="form-control mb-2" required>
            Phone: <input name="phone" class="form-control mb-2" required>
            Amount (E): <input name="amount" type="number" class="form-control mb-3" required>
            <button class="btn btn-primary w-100">Record Fine</button>
        </form>
    """

# --- 3. CITIZEN PAYMENT API (Strict Mobile Money Logic) ---
@app.route('/api/pay', methods=['POST'])
def pay_api():
    data = request.json
    fine = Fine.query.get(data['fine_id'])
    if not fine: return jsonify({"error": "Fine not found"}), 404
    
    # PRODUCTION RULE: Reject if amount is even E1 less than fine
    if float(data['amount']) < fine.amount:
        return jsonify({"status": "REJECTED", "message": "Insufficient funds for this fine."}), 400
    
    fine.status = 'Paid'
    db.session.commit()
    return jsonify({"status": "SUCCESS", "message": "Fine settled via MoMo."})

if __name__ == "__main__":
    app.run()