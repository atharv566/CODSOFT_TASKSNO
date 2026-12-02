from flask import Flask, request, jsonify
import sqlite3
from pathlib import Path

app = Flask(__name__)
DB_PATH = Path(__file__).with_name("tasks.db")

def connect():
    conn=sqlite3.connect(DB_PATH)
    conn.row_factory=sqlite3.Row
    return conn

def init_db():
    with connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                completed INTEGER NOT NULL DEFAULT 0 CHECK(completed IN (0,1)),
                priority TEXT NOT NULL DEFAULT 'medium' CHECK(priority IN ('low','medium','high')),
                category TEXT DEFAULT '',
                due_date TEXT DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

def error(message,status=400):
    return jsonify({"error":message}),status

def validate(data, partial=False):
    if not isinstance(data,dict): return "Request body must be a JSON object."
    if not partial and not str(data.get("title","")).strip(): return "title is required."
    if "title" in data and (not isinstance(data["title"],str) or not data["title"].strip()):
        return "title must be a non-empty string."
    if "description" in data and not isinstance(data["description"],str): return "description must be a string."
    if "category" in data and not isinstance(data["category"],str): return "category must be a string."
    if "due_date" in data and not isinstance(data["due_date"],str): return "due_date must be a string (YYYY-MM-DD)."
    if "completed" in data and data["completed"] not in (True,False,0,1): return "completed must be true or false."
    if "priority" in data and data["priority"] not in ("low","medium","high"): return "priority must be low, medium, or high."
    return None

@app.get("/")
def home():
    return jsonify({"message":"To-Do List Backend API","endpoints":{
        "tasks":"GET/POST /api/tasks","single_task":"GET/PUT/PATCH/DELETE /api/tasks/<id>",
        "complete":"PATCH /api/tasks/<id>/status"
    }})

@app.route("/api/tasks",methods=["GET","POST"])
def tasks():
    if request.method=="POST":
        data=request.get_json(silent=True)
        problem=validate(data)
        if problem: return error(problem)
        values=(data["title"].strip(),data.get("description",""),int(bool(data.get("completed",False))),
                data.get("priority","medium"),data.get("category",""),data.get("due_date",""))
        with connect() as db:
            cur=db.execute("INSERT INTO tasks(title,description,completed,priority,category,due_date) VALUES(?,?,?,?,?,?)",values)
            row=db.execute("SELECT * FROM tasks WHERE id=?",(cur.lastrowid,)).fetchone()
        result=dict(row); result["completed"]=bool(result["completed"])
        return jsonify(result),201

    status=request.args.get("status","all").lower()
    if status not in ("all","completed","pending"): return error("status must be all, completed, or pending.")
    search=request.args.get("search","").strip()
    where=[]; params=[]
    if status!="all":
        where.append("completed=?"); params.append(1 if status=="completed" else 0)
    if search:
        where.append("(title LIKE ? OR description LIKE ? OR category LIKE ?)")
        params += [f"%{search}%"]*3
    clause=("WHERE "+" AND ".join(where)) if where else ""
    sort=request.args.get("sort","created_at").lower()
    if sort not in ("created_at","title","priority","due_date"): return error("Invalid sort field.")
    order=request.args.get("order","desc").lower()
    if order not in ("asc","desc"): return error("order must be asc or desc.")
    try:
        page=max(1,int(request.args.get("page",1)))
        limit=min(100,max(1,int(request.args.get("limit",10))))
    except ValueError: return error("page and limit must be integers.")
    with connect() as db:
        total=db.execute(f"SELECT COUNT(*) FROM tasks {clause}",params).fetchone()[0]
        rows=db.execute(f"SELECT * FROM tasks {clause} ORDER BY {sort} {order.upper()} LIMIT ? OFFSET ?",
                        params+[limit,(page-1)*limit]).fetchall()
    items=[]
    for row in rows:
        item=dict(row); item["completed"]=bool(item["completed"]); items.append(item)
    return jsonify({"items":items,"page":page,"limit":limit,"total":total,"pages":(total+limit-1)//limit})

@app.route("/api/tasks/<int:task_id>",methods=["GET","PUT","PATCH","DELETE"])
def task(task_id):
    with connect() as db:
        row=db.execute("SELECT * FROM tasks WHERE id=?",(task_id,)).fetchone()
        if not row: return error("Task not found.",404)
        if request.method=="GET":
            item=dict(row); item["completed"]=bool(item["completed"]); return jsonify(item)
        if request.method=="DELETE":
            db.execute("DELETE FROM tasks WHERE id=?",(task_id,))
            return jsonify({"message":"Task deleted successfully."})
        data=request.get_json(silent=True)
        problem=validate(data,partial=True)
        if problem: return error(problem)
        allowed=("title","description","completed","priority","category","due_date")
        updates={k:v for k,v in data.items() if k in allowed}
        if not updates: return error("Provide at least one field to update.")
        if "completed" in updates: updates["completed"]=int(bool(updates["completed"]))
        if "title" in updates: updates["title"]=updates["title"].strip()
        assignments=", ".join(f"{k}=?" for k in updates)
        db.execute(f"UPDATE tasks SET {assignments} WHERE id=?",list(updates.values())+[task_id])
        updated=db.execute("SELECT * FROM tasks WHERE id=?",(task_id,)).fetchone()
        item=dict(updated); item["completed"]=bool(item["completed"]); return jsonify(item)

@app.patch("/api/tasks/<int:task_id>/status")
def update_status(task_id):
    data=request.get_json(silent=True)
    if not isinstance(data,dict) or "completed" not in data:
        return error("Provide completed: true or false.")
    problem=validate({"completed":data["completed"]},partial=True)
    if problem: return error(problem)
    with connect() as db:
        row=db.execute("SELECT id FROM tasks WHERE id=?",(task_id,)).fetchone()
        if not row: return error("Task not found.",404)
        db.execute("UPDATE tasks SET completed=? WHERE id=?",(int(bool(data["completed"])),task_id))
        item=dict(db.execute("SELECT * FROM tasks WHERE id=?",(task_id,)).fetchone())
    item["completed"]=bool(item["completed"])
    return jsonify(item)

if __name__=="__main__":
    init_db()
    app.run(debug=True,port=5002)
