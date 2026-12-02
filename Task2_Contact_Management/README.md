# Task 2 – Contact Management System

Flask REST API with SQLite storage. Includes contact CRUD, input validation, duplicate-email prevention, search, sorting and pagination.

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
Server: `http://127.0.0.1:5001`

The SQLite database (`contacts.db`) is created automatically on startup.

## Endpoints
| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/contacts` | List contacts |
| POST | `/api/contacts` | Create contact |
| GET | `/api/contacts/<id>` | Get contact |
| PUT/PATCH | `/api/contacts/<id>` | Update contact |
| DELETE | `/api/contacts/<id>` | Delete contact |

List query parameters: `search`, `sort` (`name,email,phone,company,created_at`), `order` (`asc/desc`), `page`, `limit`.

## Example POST body
```json
{
  "name": "Aarav Patil",
  "email": "aarav@example.com",
  "phone": "+91 9876543210",
  "address": "Belagavi, Karnataka",
  "company": "Example Pvt Ltd"
}
```
Use Postman with `Content-Type: application/json`. This is a local learning project; authentication is not included.
