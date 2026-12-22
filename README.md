# Society-Management-System
This is my solution to common management problems encountered by our University(NUST) societies.
# Society Desk

A lightweight **Flask + SQLite3** web app that replaces manual paper registers for university societies. Built for **CS-117 (Applications of ICT), SEECS**.

## Problem & Solution
Societies previously relied on loose paper registers, leading to lost records and duty confusion. **Society Desk** centralizes everything into four core modules with full CRUD, live search, and CSV export:

- **Members:** Names, posts, and phone numbers.
- **Duties:** Assigned tasks, venues, dates, and a **7-day upcoming alert** on the Home page.
- **Finance:** Income/expense tracking, balance, and a monthly bar chart (`pandas` + `matplotlib`).
- **Equipment:** Inventory split into `available` and `required` items.

## Run Locally
```bash
pip install -r requirements.txt
python app.py
```
Open **http://127.0.0.1:5050**. (`society.db` is auto-created with sample data on first run; delete it to reset.)

## Tech Stack & Structure
- **Stack:** Python 3, Flask, SQLite3, Pandas, Matplotlib, HTML/CSS/JS
- **Files:** `app.py` (routes, DB, validation, charts) · `templates/` (Jinja2 views) · `static/style.css` (styling) · `requirements.txt`

## Database Tables
`members` · `duties` (FK → `members` `ON DELETE CASCADE`) · `finance` · `equipment`
