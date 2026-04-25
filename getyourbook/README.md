# Get Your Book

A complete online library and bookstore web app built with Flask.

Visitors can browse a catalogue of books, search and filter, and read about each title.
Registered users can borrow books for 14 days, save favourites, leave reviews, suggest new
titles and track their borrowing history. Admins can manage books, users, suggestions and
moderate comments.

## Features

- Public book catalogue with search by title/author and filter by genre
- User registration, login, logout, password-recovery (demo) with hashed passwords
- Borrow and return books (with copy availability and due dates)
- Save books to a personal favourites list and mark books as read
- "Read online", "Listen to audiobook" and "Read PDF" links per title
- User-submitted book suggestions, with admin approve/reject workflow
- Threaded comments on each book (one level of replies, admin moderation)
- User dashboard: active borrowings, history, saved books, read list
- Admin dashboard: overview, dedicated Books and Suggestions pages, user management
- Contact form that stores messages in the database
- Responsive, modern UI (no external CSS framework)

## Stack

- Python 3.10+
- Flask 3
- SQLite (via the standard library — no external DB to install)
- Werkzeug for password hashing
- python-dotenv for configuration via `.env`
- Vanilla HTML/CSS/JS (Jinja templates)

## Running locally

```bash
cd getyourbook
pip install -r requirements.txt

# 1) Create your local secrets file (gitignored)
cp .env.example .env        # Windows PowerShell: copy .env.example .env

# 2) Generate a fresh SECRET_KEY and paste it into .env
python -c "import secrets; print(secrets.token_hex(32))"

# 3) Run the app
python app.py
```

Then open <http://127.0.0.1:5000>.

The first run creates `library.db` automatically and seeds it with sample books plus an
admin account using the credentials from your `.env` (defaults: `admin` / `admin123`).
**Change `ADMIN_PASSWORD` in `.env` before the first run if you want a different default
admin password**, and always set your own `SECRET_KEY`.

## Configuration (`.env`)

All sensitive / environment-specific settings live in `.env` (which is gitignored).
A safe template is committed as `.env.example`. Supported variables:

| Variable | Default | Purpose |
|----------|---------|---------|
| `SECRET_KEY` | _required_ | Signs Flask session cookies. Use a 64-char random hex string. |
| `FLASK_DEBUG` | `true` | Enable Flask debug mode (set `false` in production). |
| `HOST` | `127.0.0.1` | Interface to bind. Use `0.0.0.0` to expose on the LAN. |
| `PORT` | `5000` | HTTP port. |
| `BORROW_DAYS` | `14` | How long a borrow lasts. |
| `DATABASE_PATH` | `./library.db` | Where the SQLite file lives. |
| `ADMIN_USERNAME` | `admin` | First-run admin username (only used when DB has no users). |
| `ADMIN_EMAIL` | `admin@getyourbook.com` | First-run admin email. |
| `ADMIN_PASSWORD` | `admin123` | First-run admin password. |

If `SECRET_KEY` is missing the app boots with an ephemeral random one and prints a
warning — sessions won't survive a restart, so always set it for real use.

## Project structure

```
project_1_librarywebsite/
├── .gitignore                      Hides .env, library.db, __pycache__, etc.
├── getyourbook/                    ← the live Flask app
│   ├── app.py                      Flask application + routes + DB helpers
│   ├── requirements.txt
│   ├── library.db                  SQLite database (auto-created, gitignored)
│   ├── .env                        Local secrets (gitignored — copy from .env.example)
│   ├── .env.example                Template committed for collaborators
│   ├── README.md
│   ├── static/
│   │   ├── css/style.css           Modern responsive styles
│   │   ├── js/main.js              Nav toggle + flash auto-dismiss
│   │   └── images/                 Book covers, hero, social icons
│   └── templates/                  Jinja templates
│       ├── base.html, home.html
│       ├── books.html, book_detail.html, _book_card.html, _cover.html
│       ├── login.html, signup.html, forgot_password.html
│       ├── dashboard.html, suggest.html
│       ├── admin.html, admin_books.html, admin_suggestions.html
│       ├── admin_book_form.html, _admin_nav.html
│       ├── about.html, contact.html
│       └── 404.html
```

## Database schema

| Table | Purpose |
|-------|---------|
| `users` | Accounts with hashed passwords and admin flag |
| `books` | Book catalogue (title, author, genre, copies, price, cover, read/listen/PDF URLs) |
| `borrowings` | Borrow transactions with due / returned timestamps |
| `saved_books` | Personal favourites list per user |
| `read_books` | Books a user has marked as read |
| `book_suggestions` | User suggestions awaiting admin review |
| `book_comments` | Threaded reviews + replies (with soft delete) |
| `contact_messages` | Submissions from the contact form |

## Pushing to Git safely

1. From the project root run `git init` (or use your existing repo).
2. Confirm `.env` and `library.db` are ignored: `git status` should not list them.
3. `git add .` then `git commit -m "Initial commit"` and push.

If you ever accidentally commit `.env`, treat the SECRET_KEY as compromised — generate a
new one with `python -c "import secrets; print(secrets.token_hex(32))"` and rewrite history
or rotate the key.

## Notes

- The forgot-password flow is demo-only (no email is sent).
- To reset the database, just delete `library.db` and restart the app.
