# Task 3 – To-Do List Backend

Flask REST API with SQLite database. Supports task CRUD, completed/pending status, search, filtering, validation, priority, category and due date.

## Run
```bash
python -m venv venv
# Windows:
venv\Scripts\activate
# macOS/Linux:
source venv/bin/activate
pip install -r requirements.txt
python app.py
```
Server: `http://127.0.0.1:5002`

The SQLite database (`tasks.db`) is created automatically.

## Endpoints
| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/tasks` | List tasks |
| POST | `/api/tasks` | Create task |
| GET | `/api/tasks/<id>` | Get task |
| PUT/PATCH | `/api/tasks/<id>` | Update task |
| DELETE | `/api/tasks/<id>` | Delete task |
| PATCH | `/api/tasks/<id>/status` | Mark completed/pending |

List query parameters: `status` (`all/completed/pending`), `search`, `sort` (`created_at,title,priority,due_date`), `order` (`asc/desc`), `page`, `limit`.

## Example POST body
```json
{
  "title": "Complete internship task",
  "description": "Test the API in Postman",
  "priority": "high",
  "category": "Internship",
  "due_date": "2026-12-01",
  "completed": false
}
```
Use Postman with `Content-Type: application/json`. This is a local learning project; authentication is not included.
