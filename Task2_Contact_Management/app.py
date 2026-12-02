from flask import Flask, request, jsonify
import sqlite3, re
from pathlib import Path

app = Flask(__name__)
DB_PATH = Path(__file__).with_name("contacts.db")

def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS contacts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                phone TEXT NOT NULL,
                address TEXT DEFAULT '',
                company TEXT DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

def error(message, status=400):
    return jsonify({"error": message}), status

def validate(data, partial=False):
    if not isinstance(data, dict):
        return "Request body must be a JSON object."
    required = ("name", "email", "phone")
    if not partial:
        missing = [k for k in required if not str(data.get(k, "")).strip()]
        if missing:
            return "Required fields: " + ", ".join(missing)
    for key in ("name", "email", "phone", "address", "company"):
        if key in data and not isinstance(data[key], str):
            return f"{key} must be a string."
    if data.get("email") and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", data["email"].strip()):
        return "Please provide a valid email address."
    if data.get("phone") and len(re.sub(r"\D", "", data["phone"])) < 7:
        return "Phone number must contain at least 7 digits."
    return None

@app.get("/")
def home():
    return jsonify({"message":"Contact Management API","endpoints":{
        "contacts":"GET/POST /api/contacts","single_contact":"GET/PUT/DELETE /api/contacts/<id>"
    }})

@app.route("/api/contacts", methods=["GET", "POST"])
def contacts():
    if request.method == "POST":
        data = request.get_json(silent=True)
        problem = validate(data)
        if problem: return error(problem)
        values = [data.get(k, "").strip() for k in ("name","email","phone","address","company")]
        try:
            with connect() as db:
                cur = db.execute("INSERT INTO contacts(name,email,phone,address,company) VALUES(?,?,?,?,?)", values)
                row = db.execute("SELECT * FROM contacts WHERE id=?", (cur.lastrowid,)).fetchone()
            return jsonify(dict(row)), 201
        except sqlite3.IntegrityError:
            return error("A contact with this email already exists.", 409)

    query = request.args.get("search", "").strip()
    sort = request.args.get("sort", "name").lower()
    order = request.args.get("order", "asc").lower()
    allowed = {"name","email","phone","company","created_at"}
    if sort not in allowed: return error("Invalid sort field.")
    if order not in ("asc","desc"): return error("order must be asc or desc.")
    try:
        page=max(1,int(request.args.get("page",1)))
        limit=min(100,max(1,int(request.args.get("limit",10))))
    except ValueError: return error("page and limit must be integers.")
    where="WHERE name LIKE ? OR email LIKE ? OR phone LIKE ?" if query else ""
    params=[f"%{query}%"]*3 if query else []
    with connect() as db:
        total=db.execute(f"SELECT COUNT(*) FROM contacts {where}",params).fetchone()[0]
        rows=db.execute(f"SELECT * FROM contacts {where} ORDER BY {sort} {order.upper()} LIMIT ? OFFSET ?",
                        params+[limit,(page-1)*limit]).fetchall()
    return jsonify({"items":[dict(r) for r in rows],"page":page,"limit":limit,"total":total,
                    "pages":(total+limit-1)//limit})

@app.route("/api/contacts/<int:contact_id>", methods=["GET","PUT","PATCH","DELETE"])
def contact(contact_id):
    with connect() as db:
        row=db.execute("SELECT * FROM contacts WHERE id=?",(contact_id,)).fetchone()
        if not row: return error("Contact not found.",404)
        if request.method == "GET": return jsonify(dict(row))
        if request.method == "DELETE":
            db.execute("DELETE FROM contacts WHERE id=?",(contact_id,))
            return jsonify({"message":"Contact deleted successfully."})
        data=request.get_json(silent=True)
        problem=validate(data, partial=True)
        if problem: return error(problem)
        allowed=("name","email","phone","address","company")
        updates={k:v.strip() for k,v in data.items() if k in allowed}
        if not updates: return error("Provide at least one field to update.")
        for key in ("name","email","phone"):
            if key in updates and not updates[key]: return error(f"{key} cannot be empty.")
        assignments=", ".join(f"{k}=?" for k in updates)
        try:
            db.execute(f"UPDATE contacts SET {assignments} WHERE id=?",list(updates.values())+[contact_id])
            updated=db.execute("SELECT * FROM contacts WHERE id=?",(contact_id,)).fetchone()
            return jsonify(dict(updated))
        except sqlite3.IntegrityError:
            return error("A contact with this email already exists.",409)

if __name__ == "__main__":
    init_db()
    app.run(debug=True, port=5001)
