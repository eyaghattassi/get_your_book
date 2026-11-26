"""Get Your Book - Online Library Web App.

Run:
    pip install -r requirements.txt
    cp .env.example .env      # then edit .env to set your own SECRET_KEY
    python app.py

Then open http://127.0.0.1:5000

The first run auto-creates an admin account using the credentials from
``.env`` (``ADMIN_USERNAME`` / ``ADMIN_EMAIL`` / ``ADMIN_PASSWORD``).
"""
from __future__ import annotations

import os
import secrets
import sqlite3
import warnings
from contextlib import closing
from datetime import datetime, timedelta
from functools import wraps

from dotenv import load_dotenv
from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Load environment variables from a local ``.env`` file if present. The file is
# gitignored so each developer / deployment ships their own secrets.
load_dotenv(os.path.join(BASE_DIR, ".env"))


def _env_bool(name: str, default: bool = False) -> bool:
    """Read a truthy environment variable (``1/true/yes/on``)."""
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


# ----- Configuration loaded from environment ---------------------------------
SECRET_KEY = os.environ.get("SECRET_KEY")
if not SECRET_KEY:
    # Fall back to an ephemeral random key so the dev server still boots, but
    # warn loudly so the developer remembers to create ``.env``. Sessions won't
    # survive a restart with this fallback.
    SECRET_KEY = secrets.token_hex(32)
    warnings.warn(
        "No SECRET_KEY set in the environment - falling back to a random one. "
        "Copy .env.example to .env and set SECRET_KEY for stable sessions.",
        RuntimeWarning,
        stacklevel=2,
    )

DB_PATH = os.environ.get("DATABASE_PATH") or os.path.join(BASE_DIR, "library.db")
DEBUG = _env_bool("FLASK_DEBUG", default=True)
HOST = os.environ.get("HOST", "127.0.0.1")
try:
    PORT = int(os.environ.get("PORT", "5000"))
except ValueError:
    PORT = 5000
try:
    BORROW_DAYS = int(os.environ.get("BORROW_DAYS", "14"))
except ValueError:
    BORROW_DAYS = 14

# Credentials used only on first run, when there are zero users in the DB.
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@getyourbook.com")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")

app = Flask(__name__)
app.config["SECRET_KEY"] = SECRET_KEY
app.config["BORROW_DAYS"] = BORROW_DAYS


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------
def get_db() -> sqlite3.Connection:
    """Return a per-request SQLite connection."""
    if "db" not in g:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        g.db = conn
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


SAMPLE_BOOKS = [
    {
        "title": "Pride and Prejudice",
        "author": "Jane Austen",
        "genre": "Romance",
        "description": "The witty courtship between Elizabeth Bennet and the proud Mr. Darcy, a beloved classic of English literature.",
        "cover_image": "https://www.gutenberg.org/cache/epub/1342/pg1342.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/1342/1342-h/1342-h.htm",
        "listen_url": "https://librivox.org/pride-and-prejudice-by-jane-austen-2/",
        "pdf_url": "https://www.planetebook.com/free-ebooks/pride-and-prejudice.pdf",
        "total_copies": 5,
        "price": 12.99,
    },
    {
        "title": "Frankenstein",
        "author": "Mary Shelley",
        "genre": "Gothic Horror",
        "description": "The chilling tale of scientist Victor Frankenstein and the creature he brings to life.",
        "cover_image": "https://www.gutenberg.org/cache/epub/84/pg84.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/84/84-h/84-h.htm",
        "listen_url": "https://librivox.org/frankenstein-or-the-modern-prometheus-by-mary-wollstonecraft-shelley/",
        "pdf_url": "https://www.planetebook.com/free-ebooks/frankenstein.pdf",
        "total_copies": 4,
        "price": 10.50,
    },
    {
        "title": "The Adventures of Sherlock Holmes",
        "author": "Arthur Conan Doyle",
        "genre": "Mystery",
        "description": "Twelve classic short stories featuring the brilliant detective Sherlock Holmes and his loyal friend Dr. Watson.",
        "cover_image": "https://www.gutenberg.org/cache/epub/1661/pg1661.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/1661/1661-h/1661-h.htm",
        "listen_url": "https://librivox.org/the-adventures-of-sherlock-holmes-by-sir-arthur-conan-doyle/",
        "pdf_url": "https://www.planetebook.com/free-ebooks/the-adventures-of-sherlock-holmes.pdf",
        "total_copies": 6,
        "price": 14.00,
    },
    {
        "title": "Alice's Adventures in Wonderland",
        "author": "Lewis Carroll",
        "genre": "Fantasy",
        "description": "Alice falls down a rabbit hole into a strange world full of peculiar characters and unforgettable adventures.",
        "cover_image": "https://www.gutenberg.org/cache/epub/11/pg11.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/11/11-h/11-h.htm",
        "listen_url": "https://librivox.org/alices-adventures-in-wonderland-by-lewis-carroll-3/",
        "pdf_url": "https://www.planetebook.com/free-ebooks/alices-adventures-in-wonderland.pdf",
        "total_copies": 5,
        "price": 9.95,
    },
    {
        "title": "Dracula",
        "author": "Bram Stoker",
        "genre": "Gothic Horror",
        "description": "The original vampire novel, told through letters and journals as Count Dracula moves from Transylvania to England.",
        "cover_image": "https://www.gutenberg.org/cache/epub/345/pg345.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/345/345-h/345-h.htm",
        "listen_url": "https://librivox.org/dracula-by-bram-stoker/",
        "pdf_url": "https://www.planetebook.com/free-ebooks/dracula.pdf",
        "total_copies": 4,
        "price": 13.25,
    },
    {
        "title": "The Adventures of Tom Sawyer",
        "author": "Mark Twain",
        "genre": "Adventure",
        "description": "Boyhood adventures along the Mississippi River, with treasure hunts, mischief, and a dose of growing up.",
        "cover_image": "https://www.gutenberg.org/cache/epub/74/pg74.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/74/74-h/74-h.htm",
        "listen_url": "https://librivox.org/the-adventures-of-tom-sawyer-by-mark-twain/",
        "pdf_url": "https://www.planetebook.com/free-ebooks/the-adventures-of-tom-sawyer.pdf",
        "total_copies": 5,
        "price": 11.50,
    },
    {
        "title": "A Tale of Two Cities",
        "author": "Charles Dickens",
        "genre": "Historical Fiction",
        "description": "Set against the backdrop of the French Revolution, a story of love, sacrifice, and redemption.",
        "cover_image": "https://www.gutenberg.org/cache/epub/98/pg98.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/98/98-h/98-h.htm",
        "listen_url": "https://librivox.org/a-tale-of-two-cities-by-charles-dickens-2/",
        "pdf_url": "https://www.planetebook.com/free-ebooks/a-tale-of-two-cities.pdf",
        "total_copies": 3,
        "price": 12.75,
    },
    {
        "title": "Moby-Dick",
        "author": "Herman Melville",
        "genre": "Adventure",
        "description": "Captain Ahab's obsessive hunt for the great white whale, in one of literature's most epic sea novels.",
        "cover_image": "https://www.gutenberg.org/cache/epub/2701/pg2701.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/2701/2701-h/2701-h.htm",
        "listen_url": "https://librivox.org/moby-dick-by-herman-melville/",
        "pdf_url": "https://www.planetebook.com/free-ebooks/moby-dick.pdf",
        "total_copies": 3,
        "price": 15.99,
    },
    {
        "title": "The Picture of Dorian Gray",
        "author": "Oscar Wilde",
        "genre": "Gothic Horror",
        "description": "A young man's beauty is preserved in life while a portrait bears the marks of his sins.",
        "cover_image": "https://www.gutenberg.org/cache/epub/174/pg174.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/174/174-h/174-h.htm",
        "listen_url": "https://librivox.org/the-picture-of-dorian-gray-by-oscar-wilde-2/",
        "pdf_url": "https://www.planetebook.com/free-ebooks/the-picture-of-dorian-gray.pdf",
        "total_copies": 4,
        "price": 11.25,
    },
    {
        "title": "Wuthering Heights",
        "author": "Emily Brontë",
        "genre": "Romance",
        "description": "A passionate, tragic love between Heathcliff and Catherine on the Yorkshire moors.",
        "cover_image": "https://www.gutenberg.org/cache/epub/768/pg768.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/768/768-h/768-h.htm",
        "listen_url": "https://librivox.org/wuthering-heights-by-emily-bronte/",
        "pdf_url": "https://www.planetebook.com/free-ebooks/wuthering-heights.pdf",
        "total_copies": 4,
        "price": 12.00,
    },
    {
        "title": "Jane Eyre",
        "author": "Charlotte Brontë",
        "genre": "Romance",
        "description": "An orphan governess finds love and independence at the mysterious Thornfield Hall.",
        "cover_image": "https://www.gutenberg.org/cache/epub/1260/pg1260.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/1260/1260-h/1260-h.htm",
        "listen_url": "https://librivox.org/jane-eyre-by-charlotte-bronte/",
        "pdf_url": "https://www.planetebook.com/free-ebooks/jane-eyre.pdf",
        "total_copies": 5,
        "price": 13.50,
    },
    {
        "title": "Little Women",
        "author": "Louisa May Alcott",
        "genre": "Romance",
        "description": "The lives, loves, and ambitions of the four March sisters during and after the American Civil War.",
        "cover_image": "https://www.gutenberg.org/cache/epub/514/pg514.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/514/514-h/514-h.htm",
        "listen_url": "https://librivox.org/little-women-by-louisa-may-alcott-2/",
        "pdf_url": "https://www.planetebook.com/free-ebooks/little-women.pdf",
        "total_copies": 4,
        "price": 12.50,
    },
    {
        "title": "The War of the Worlds",
        "author": "H. G. Wells",
        "genre": "Science Fiction",
        "description": "Martians invade Victorian England in this pioneering science-fiction novel.",
        "cover_image": "https://www.gutenberg.org/cache/epub/36/pg36.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/36/36-h/36-h.htm",
        "listen_url": "https://librivox.org/the-war-of-the-worlds-by-h-g-wells/",
        "pdf_url": "https://www.planetebook.com/free-ebooks/the-war-of-the-worlds.pdf",
        "total_copies": 4,
        "price": 11.99,
    },
    {
        "title": "The Time Machine",
        "author": "H. G. Wells",
        "genre": "Science Fiction",
        "description": "An inventor travels to the distant future and discovers the fate of humanity.",
        "cover_image": "https://www.gutenberg.org/cache/epub/35/pg35.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/35/35-h/35-h.htm",
        "listen_url": "https://librivox.org/the-time-machine-by-h-g-wells-2/",
        "pdf_url": "https://www.planetebook.com/free-ebooks/the-time-machine.pdf",
        "total_copies": 5,
        "price": 9.50,
    },
    {
        "title": "Treasure Island",
        "author": "Robert Louis Stevenson",
        "genre": "Adventure",
        "description": "A young boy joins a treasure-hunting voyage and crosses paths with the cunning pirate Long John Silver.",
        "cover_image": "https://www.gutenberg.org/cache/epub/120/pg120.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/120/120-h/120-h.htm",
        "listen_url": "https://librivox.org/treasure-island-by-robert-louis-stevenson/",
        "pdf_url": "https://www.planetebook.com/free-ebooks/treasure-island.pdf",
        "total_copies": 5,
        "price": 10.99,
    },
    {
        "title": "The Strange Case of Dr Jekyll and Mr Hyde",
        "author": "Robert Louis Stevenson",
        "genre": "Mystery",
        "description": "A respected London doctor harbours a terrifying secret in this iconic novella.",
        "cover_image": "https://www.gutenberg.org/cache/epub/43/pg43.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/43/43-h/43-h.htm",
        "listen_url": "https://librivox.org/the-strange-case-of-dr-jekyll-and-mr-hyde-by-robert-louis-stevenson/",
        "pdf_url": "https://www.planetebook.com/free-ebooks/the-strange-case-of-dr-jekyll-and-mr-hyde.pdf",
        "total_copies": 4,
        "price": 8.95,
    },
    {
        "title": "Crime and Punishment",
        "author": "Fyodor Dostoevsky",
        "genre": "Psychological Fiction",
        "description": "A poor ex-student commits a brutal crime and is consumed by guilt in 19th-century St. Petersburg.",
        "cover_image": "https://www.gutenberg.org/cache/epub/2554/pg2554.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/2554/2554-h/2554-h.htm",
        "listen_url": "https://librivox.org/crime-and-punishment-by-fyodor-dostoyevsky/",
        "pdf_url": None,
        "total_copies": 4,
        "price": 14.50,
    },
    {
        "title": "Anna Karenina",
        "author": "Leo Tolstoy",
        "genre": "Romance",
        "description": "A sweeping Russian novel of love, betrayal, and the price of social transgression.",
        "cover_image": "https://www.gutenberg.org/cache/epub/1399/pg1399.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/1399/1399-h/1399-h.htm",
        "listen_url": "https://librivox.org/anna-karenina-by-leo-tolstoy/",
        "pdf_url": None,
        "total_copies": 3,
        "price": 15.99,
    },
    {
        "title": "Heart of Darkness",
        "author": "Joseph Conrad",
        "genre": "Adventure",
        "description": "A haunting voyage up the Congo River into the heart of colonial Africa.",
        "cover_image": "https://www.gutenberg.org/cache/epub/219/pg219.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/219/219-h/219-h.htm",
        "listen_url": "https://librivox.org/heart-of-darkness-by-joseph-conrad/",
        "pdf_url": None,
        "total_copies": 4,
        "price": 9.50,
    },
    {
        "title": "The Call of the Wild",
        "author": "Jack London",
        "genre": "Adventure",
        "description": "A domesticated dog rediscovers his primal instincts amid the Yukon Gold Rush.",
        "cover_image": "https://www.gutenberg.org/cache/epub/215/pg215.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/215/215-h/215-h.htm",
        "listen_url": "https://librivox.org/the-call-of-the-wild-by-jack-london/",
        "pdf_url": None,
        "total_copies": 5,
        "price": 8.25,
    },
    {
        "title": "Around the World in Eighty Days",
        "author": "Jules Verne",
        "genre": "Adventure",
        "description": "Phileas Fogg accepts a wager to circle the globe in just eighty days.",
        "cover_image": "https://www.gutenberg.org/cache/epub/103/pg103.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/103/103-h/103-h.htm",
        "listen_url": "https://librivox.org/around-the-world-in-80-days-by-jules-verne/",
        "pdf_url": None,
        "total_copies": 4,
        "price": 9.75,
    },
    {
        "title": "Twenty Thousand Leagues Under the Sea",
        "author": "Jules Verne",
        "genre": "Science Fiction",
        "description": "An epic underwater journey aboard Captain Nemo's mysterious submarine, the Nautilus.",
        "cover_image": "https://www.gutenberg.org/cache/epub/164/pg164.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/164/164-h/164-h.htm",
        "listen_url": "https://librivox.org/20000-leagues-under-the-sea-version-2-by-jules-verne/",
        "pdf_url": None,
        "total_copies": 4,
        "price": 11.25,
    },
    {
        "title": "The Count of Monte Cristo",
        "author": "Alexandre Dumas",
        "genre": "Adventure",
        "description": "Edmond Dantès escapes a wrongful imprisonment and orchestrates an elaborate revenge.",
        "cover_image": "https://www.gutenberg.org/cache/epub/1184/pg1184.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/1184/1184-h/1184-h.htm",
        "listen_url": "https://librivox.org/the-count-of-monte-cristo-by-alexandre-dumas/",
        "pdf_url": None,
        "total_copies": 3,
        "price": 16.50,
    },
    {
        "title": "The Three Musketeers",
        "author": "Alexandre Dumas",
        "genre": "Adventure",
        "description": "Young d'Artagnan teams up with three loyal musketeers in service of the King of France.",
        "cover_image": "https://www.gutenberg.org/cache/epub/1257/pg1257.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/1257/1257-h/1257-h.htm",
        "listen_url": "https://librivox.org/the-three-musketeers-by-alexandre-dumas/",
        "pdf_url": None,
        "total_copies": 3,
        "price": 13.25,
    },
    {
        "title": "A Christmas Carol",
        "author": "Charles Dickens",
        "genre": "Holiday Classic",
        "description": "Ebenezer Scrooge is visited by three ghosts who show him the meaning of Christmas.",
        "cover_image": "https://www.gutenberg.org/cache/epub/46/pg46.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/46/46-h/46-h.htm",
        "listen_url": "https://librivox.org/a-christmas-carol-version-2-by-charles-dickens/",
        "pdf_url": None,
        "total_copies": 6,
        "price": 7.50,
    },
    {
        "title": "Great Expectations",
        "author": "Charles Dickens",
        "genre": "Historical Fiction",
        "description": "An orphan named Pip rises through Victorian society and learns the cost of his ambitions.",
        "cover_image": "https://www.gutenberg.org/cache/epub/1400/pg1400.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/1400/1400-h/1400-h.htm",
        "listen_url": "https://librivox.org/great-expectations-by-charles-dickens/",
        "pdf_url": None,
        "total_copies": 4,
        "price": 12.25,
    },
    {
        "title": "The Wonderful Wizard of Oz",
        "author": "L. Frank Baum",
        "genre": "Fantasy",
        "description": "Dorothy and her dog Toto travel a yellow brick road in search of a way home.",
        "cover_image": "https://www.gutenberg.org/cache/epub/55/pg55.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/55/55-h/55-h.htm",
        "listen_url": "https://librivox.org/the-wonderful-wizard-of-oz-by-l-frank-baum/",
        "pdf_url": None,
        "total_copies": 5,
        "price": 8.99,
    },
    {
        "title": "Peter Pan",
        "author": "J. M. Barrie",
        "genre": "Fantasy",
        "description": "The boy who wouldn't grow up takes the Darling children on an adventure to Neverland.",
        "cover_image": "https://www.gutenberg.org/cache/epub/16/pg16.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/16/16-h/16-h.htm",
        "listen_url": "https://librivox.org/peter-pan-by-j-m-barrie/",
        "pdf_url": None,
        "total_copies": 5,
        "price": 9.25,
    },
    {
        "title": "The Hound of the Baskervilles",
        "author": "Arthur Conan Doyle",
        "genre": "Mystery",
        "description": "Sherlock Holmes investigates a deadly curse haunting an English moorland family.",
        "cover_image": "https://www.gutenberg.org/cache/epub/2852/pg2852.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/2852/2852-h/2852-h.htm",
        "listen_url": "https://librivox.org/the-hound-of-the-baskervilles-by-sir-arthur-conan-doyle/",
        "pdf_url": None,
        "total_copies": 4,
        "price": 9.50,
    },
    {
        "title": "The Iliad",
        "author": "Homer",
        "genre": "Epic Poetry",
        "description": "The legendary Greek epic of the Trojan War, told in soaring verse.",
        "cover_image": "https://www.gutenberg.org/cache/epub/2199/pg2199.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/2199/2199-h/2199-h.htm",
        "listen_url": "https://librivox.org/the-iliad-by-homer/",
        "pdf_url": None,
        "total_copies": 3,
        "price": 13.99,
    },
    {
        "title": "Walden",
        "author": "Henry David Thoreau",
        "genre": "Philosophy",
        "description": "Thoreau's reflective account of two years of simple living beside Walden Pond.",
        "cover_image": "https://www.gutenberg.org/cache/epub/205/pg205.cover.medium.jpg",
        "read_url": "https://www.gutenberg.org/files/205/205-h/205-h.htm",
        "listen_url": "https://librivox.org/walden-by-henry-david-thoreau/",
        "pdf_url": None,
        "total_copies": 4,
        "price": 10.50,
    },
]


def init_db() -> None:
    """Create tables and seed sample data; safely migrate older databases."""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                is_admin INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS books (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                author TEXT NOT NULL,
                genre TEXT NOT NULL,
                description TEXT,
                cover_image TEXT,
                read_url TEXT,
                listen_url TEXT,
                pdf_url TEXT,
                total_copies INTEGER NOT NULL DEFAULT 1,
                price REAL NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS borrowings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                book_id INTEGER NOT NULL,
                borrowed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                due_at TEXT NOT NULL,
                returned_at TEXT,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS saved_books (
                user_id INTEGER NOT NULL,
                book_id INTEGER NOT NULL,
                saved_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (user_id, book_id),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS read_books (
                user_id INTEGER NOT NULL,
                book_id INTEGER NOT NULL,
                marked_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (user_id, book_id),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS contact_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                first_name TEXT NOT NULL,
                last_name TEXT NOT NULL,
                email TEXT NOT NULL,
                subscribe INTEGER NOT NULL DEFAULT 0,
                message TEXT NOT NULL,
                sent_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS book_suggestions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                author TEXT NOT NULL,
                genre TEXT,
                description TEXT,
                cover_image TEXT,
                read_url TEXT,
                listen_url TEXT,
                pdf_url TEXT,
                reason TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                admin_note TEXT,
                created_book_id INTEGER,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                reviewed_at TEXT,
                reviewed_by INTEGER,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (reviewed_by) REFERENCES users(id) ON DELETE SET NULL,
                FOREIGN KEY (created_book_id) REFERENCES books(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS book_comments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                book_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                parent_id INTEGER,
                body TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                deleted INTEGER NOT NULL DEFAULT 0,
                deleted_by INTEGER,
                deleted_at TEXT,
                FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (parent_id) REFERENCES book_comments(id) ON DELETE CASCADE,
                FOREIGN KEY (deleted_by) REFERENCES users(id) ON DELETE SET NULL
            );

            CREATE INDEX IF NOT EXISTS idx_book_comments_book
                ON book_comments(book_id);
            CREATE INDEX IF NOT EXISTS idx_book_comments_parent
                ON book_comments(parent_id);
            """
        )

        existing_cols = {row[1] for row in conn.execute("PRAGMA table_info(books)").fetchall()}
        if "read_url" not in existing_cols:
            conn.execute("ALTER TABLE books ADD COLUMN read_url TEXT")
        if "listen_url" not in existing_cols:
            conn.execute("ALTER TABLE books ADD COLUMN listen_url TEXT")
        if "pdf_url" not in existing_cols:
            conn.execute("ALTER TABLE books ADD COLUMN pdf_url TEXT")

        suggestion_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(book_suggestions)").fetchall()
        }
        if suggestion_cols and "pdf_url" not in suggestion_cols:
            conn.execute("ALTER TABLE book_suggestions ADD COLUMN pdf_url TEXT")

        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            conn.execute(
                "INSERT INTO users (username, email, password_hash, is_admin) VALUES (?, ?, ?, 1)",
                (ADMIN_USERNAME, ADMIN_EMAIL, generate_password_hash(ADMIN_PASSWORD)),
            )

        # Clear out the generic stock placeholder covers that older seeds
        # reused for several different books (book1.jpg, book2.jpg, book3.png).
        # They never matched their book's title, so we drop them and let the
        # text-based fallback in _cover.html show the title and author instead.
        conn.execute(
            """
            UPDATE books
            SET cover_image = NULL
            WHERE cover_image IN ('book1.jpg', 'book2.jpg', 'book3.png')
            """
        )

        existing_titles = {
            row["title"]
            for row in conn.execute("SELECT title FROM books").fetchall()
        }
        for book in SAMPLE_BOOKS:
            if book["title"] in existing_titles:
                # Backfill pdf_url for previously seeded books that didn't have one.
                conn.execute(
                    "UPDATE books SET pdf_url = COALESCE(pdf_url, ?) WHERE title = ?",
                    (book.get("pdf_url"), book["title"]),
                )
                # Replace the old, mismatched Open Library cover IDs that were
                # used in earlier seeds with the correct, title-matching cover.
                # Only books still pointing at the broken legacy URL are touched
                # so any admin-customised covers are preserved.
                conn.execute(
                    """
                    UPDATE books
                    SET cover_image = ?
                    WHERE title = ?
                      AND (cover_image IS NULL
                           OR cover_image LIKE 'https://covers.openlibrary.org/b/id/%')
                    """,
                    (book["cover_image"], book["title"]),
                )
                continue
            conn.execute(
                """
                INSERT INTO books (title, author, genre, description, cover_image,
                                   read_url, listen_url, pdf_url, total_copies, price)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    book["title"], book["author"], book["genre"], book["description"],
                    book["cover_image"], book["read_url"], book["listen_url"],
                    book.get("pdf_url"), book["total_copies"], book["price"],
                ),
            )

        conn.commit()


# ---------------------------------------------------------------------------
# Auth helpers
# ---------------------------------------------------------------------------
def current_user():
    """Return the logged-in user row, or None."""
    if "user_id" not in session:
        return None
    if "_user" not in g:
        g._user = (
            get_db()
            .execute("SELECT * FROM users WHERE id = ?", (session["user_id"],))
            .fetchone()
        )
    return g._user


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_user() is None:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if user is None:
            return redirect(url_for("login", next=request.path))
        if not user["is_admin"]:
            abort(403)
        return view(*args, **kwargs)

    return wrapped


@app.context_processor
def inject_globals():
    return {"current_user": current_user(), "now": datetime.utcnow()}


@app.template_filter("cover_url")
def cover_url(value: str | None) -> str:
    """Resolve a book cover value (filename or URL) to a usable URL."""
    if not value:
        return url_for("static", filename="images/book1.jpg")
    if value.startswith("http://") or value.startswith("https://"):
        return value
    return url_for("static", filename="images/" + value)


# ---------------------------------------------------------------------------
# Public routes
# ---------------------------------------------------------------------------
@app.route("/")
def home():
    db = get_db()
    featured = db.execute(
        "SELECT * FROM books ORDER BY id DESC LIMIT 3"
    ).fetchall()
    genres = [
        row["genre"]
        for row in db.execute(
            "SELECT DISTINCT genre FROM books ORDER BY genre"
        ).fetchall()
    ]
    return render_template("home.html", featured=featured, genres=genres)


@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/contact", methods=["GET", "POST"])
def contact():
    if request.method == "POST":
        first_name = request.form.get("first_name", "").strip()
        last_name = request.form.get("last_name", "").strip()
        email = request.form.get("email", "").strip()
        subscribe = 1 if request.form.get("subscribe") else 0
        message = request.form.get("message", "").strip()

        if not (first_name and last_name and email and message):
            flash("Please fill in all required fields.", "danger")
        else:
            get_db().execute(
                """
                INSERT INTO contact_messages (first_name, last_name, email, subscribe, message)
                VALUES (?, ?, ?, ?, ?)
                """,
                (first_name, last_name, email, subscribe, message),
            )
            get_db().commit()
            flash("Thanks! Your message has been sent.", "success")
            return redirect(url_for("contact"))
    return render_template("contact.html")


@app.route("/books")
def books():
    q = request.args.get("q", "").strip()
    genre = request.args.get("genre", "").strip()
    sort = request.args.get("sort", "title")

    sort_map = {
        "title": "title ASC",
        "author": "author ASC",
        "newest": "id DESC",
        "price_low": "price ASC",
        "price_high": "price DESC",
    }
    order_by = sort_map.get(sort, "title ASC")

    sql = "SELECT * FROM books WHERE 1=1"
    params: list = []
    if q:
        sql += " AND (LOWER(title) LIKE ? OR LOWER(author) LIKE ?)"
        like = f"%{q.lower()}%"
        params += [like, like]
    if genre:
        sql += " AND genre = ?"
        params.append(genre)
    sql += f" ORDER BY {order_by}"

    db = get_db()
    results = db.execute(sql, params).fetchall()
    genres = [
        row["genre"]
        for row in db.execute(
            "SELECT DISTINCT genre FROM books ORDER BY genre"
        ).fetchall()
    ]
    return render_template(
        "books.html",
        books=results,
        genres=genres,
        q=q,
        active_genre=genre,
        sort=sort,
    )


@app.route("/books/<int:book_id>")
def book_detail(book_id: int):
    db = get_db()
    book = db.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
    if book is None:
        abort(404)

    available = available_copies(db, book_id)
    user = current_user()
    user_has_borrowed = False
    is_saved = False
    is_read = False
    if user is not None:
        user_has_borrowed = (
            db.execute(
                """
                SELECT 1 FROM borrowings
                WHERE user_id = ? AND book_id = ? AND returned_at IS NULL
                """,
                (user["id"], book_id),
            ).fetchone()
            is not None
        )
        is_saved = (
            db.execute(
                "SELECT 1 FROM saved_books WHERE user_id = ? AND book_id = ?",
                (user["id"], book_id),
            ).fetchone()
            is not None
        )
        is_read = (
            db.execute(
                "SELECT 1 FROM read_books WHERE user_id = ? AND book_id = ?",
                (user["id"], book_id),
            ).fetchone()
            is not None
        )

    # Pull every comment for this book in chronological order, then split
    # into parents and a {parent_id: [replies]} map for the template.
    raw_comments = db.execute(
        """
        SELECT c.id, c.parent_id, c.body, c.created_at,
               c.deleted, c.deleted_at,
               c.user_id, u.username AS author, u.is_admin AS author_is_admin,
               c.deleted_by, du.username AS deleted_by_username,
               du.is_admin AS deleted_by_admin
        FROM book_comments c
        LEFT JOIN users u ON u.id = c.user_id
        LEFT JOIN users du ON du.id = c.deleted_by
        WHERE c.book_id = ?
        ORDER BY c.id ASC
        """,
        (book_id,),
    ).fetchall()
    parent_comments = [c for c in raw_comments if c["parent_id"] is None]
    replies_by_parent: dict[int, list] = {}
    for c in raw_comments:
        if c["parent_id"] is not None:
            replies_by_parent.setdefault(c["parent_id"], []).append(c)
    visible_comments = sum(1 for c in raw_comments if not c["deleted"])

    return render_template(
        "book_detail.html",
        book=book,
        available=available,
        user_has_borrowed=user_has_borrowed,
        is_saved=is_saved,
        is_read=is_read,
        parent_comments=parent_comments,
        replies_by_parent=replies_by_parent,
        comment_count=visible_comments,
        comment_max_len=COMMENT_MAX_LEN,
    )


def available_copies(db: sqlite3.Connection, book_id: int) -> int:
    book = db.execute("SELECT total_copies FROM books WHERE id = ?", (book_id,)).fetchone()
    if book is None:
        return 0
    borrowed = db.execute(
        "SELECT COUNT(*) FROM borrowings WHERE book_id = ? AND returned_at IS NULL",
        (book_id,),
    ).fetchone()[0]
    return max(0, book["total_copies"] - borrowed)


# ---------------------------------------------------------------------------
# Auth routes
# ---------------------------------------------------------------------------
@app.route("/signup", methods=["GET", "POST"])
def signup():
    if current_user() is not None:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")

        errors = []
        if len(username) < 3:
            errors.append("Username must be at least 3 characters.")
        if "@" not in email:
            errors.append("Please enter a valid email.")
        if len(password) < 6:
            errors.append("Password must be at least 6 characters.")
        if password != confirm:
            errors.append("Passwords do not match.")

        if not errors:
            db = get_db()
            try:
                db.execute(
                    "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
                    (username, email, generate_password_hash(password)),
                )
                db.commit()
            except sqlite3.IntegrityError:
                errors.append("Username or email is already in use.")
            else:
                user = db.execute(
                    "SELECT * FROM users WHERE username = ?", (username,)
                ).fetchone()
                session["user_id"] = user["id"]
                flash(f"Welcome, {username}! Your account is ready.", "success")
                return redirect(url_for("dashboard"))

        for err in errors:
            flash(err, "danger")
    return render_template("signup.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user() is not None:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        identifier = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        db = get_db()
        user = db.execute(
            "SELECT * FROM users WHERE username = ? OR email = ?",
            (identifier, identifier.lower()),
        ).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session["user_id"] = user["id"]
            flash(f"Welcome back, {user['username']}!", "success")
            next_url = request.args.get("next") or url_for("dashboard")
            return redirect(next_url)
        flash("Invalid username/email or password.", "danger")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("home"))


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = (
            get_db()
            .execute("SELECT * FROM users WHERE email = ?", (email,))
            .fetchone()
        )
        # In a real app we would send an email. Here we just confirm.
        if user:
            flash(
                "A password reset link has been sent to your email (demo mode).",
                "success",
            )
        else:
            flash("No account found with that email.", "warning")
        return redirect(url_for("login"))
    return render_template("forgot_password.html")


# ---------------------------------------------------------------------------
# User dashboard / borrow & save
# ---------------------------------------------------------------------------
@app.route("/dashboard")
@login_required
def dashboard():
    user = current_user()
    db = get_db()
    active = db.execute(
        """
        SELECT b.*, br.borrowed_at, br.due_at, br.id AS borrowing_id
        FROM borrowings br
        JOIN books b ON b.id = br.book_id
        WHERE br.user_id = ? AND br.returned_at IS NULL
        ORDER BY br.borrowed_at DESC
        """,
        (user["id"],),
    ).fetchall()
    history = db.execute(
        """
        SELECT b.*, br.borrowed_at, br.due_at, br.returned_at
        FROM borrowings br
        JOIN books b ON b.id = br.book_id
        WHERE br.user_id = ? AND br.returned_at IS NOT NULL
        ORDER BY br.returned_at DESC
        LIMIT 20
        """,
        (user["id"],),
    ).fetchall()
    saved = db.execute(
        """
        SELECT b.*
        FROM saved_books s
        JOIN books b ON b.id = s.book_id
        WHERE s.user_id = ?
        ORDER BY s.saved_at DESC
        """,
        (user["id"],),
    ).fetchall()
    read = db.execute(
        """
        SELECT b.*, r.marked_at
        FROM read_books r
        JOIN books b ON b.id = r.book_id
        WHERE r.user_id = ?
        ORDER BY r.marked_at DESC
        """,
        (user["id"],),
    ).fetchall()
    suggestions = db.execute(
        """
        SELECT * FROM book_suggestions
        WHERE user_id = ?
        ORDER BY created_at DESC
        """,
        (user["id"],),
    ).fetchall()
    return render_template(
        "dashboard.html",
        active=active,
        history=history,
        saved=saved,
        read=read,
        suggestions=suggestions,
    )


@app.route("/suggest", methods=["GET", "POST"])
@login_required
def suggest_book():
    user = current_user()
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        author = request.form.get("author", "").strip()
        genre = request.form.get("genre", "").strip()
        description = request.form.get("description", "").strip()
        cover_image = request.form.get("cover_image", "").strip() or None
        read_url = request.form.get("read_url", "").strip() or None
        listen_url = request.form.get("listen_url", "").strip() or None
        pdf_url = request.form.get("pdf_url", "").strip() or None
        reason = request.form.get("reason", "").strip()

        errors = []
        if not title:
            errors.append("Please tell us the book's title.")
        if not author:
            errors.append("Please tell us the author.")

        if not errors:
            db = get_db()
            existing_book = db.execute(
                "SELECT id FROM books WHERE LOWER(title) = LOWER(?) AND LOWER(author) = LOWER(?)",
                (title, author),
            ).fetchone()
            if existing_book:
                flash(
                    "Good news — we already have this book in our catalogue!",
                    "info",
                )
                return redirect(url_for("book_detail", book_id=existing_book["id"]))

            already_pending = db.execute(
                """
                SELECT id FROM book_suggestions
                WHERE user_id = ? AND LOWER(title) = LOWER(?) AND LOWER(author) = LOWER(?)
                  AND status = 'pending'
                """,
                (user["id"], title, author),
            ).fetchone()
            if already_pending:
                flash("You already suggested this book — it's pending review.", "warning")
                return redirect(url_for("dashboard"))

            db.execute(
                """
                INSERT INTO book_suggestions
                    (user_id, title, author, genre, description, cover_image,
                     read_url, listen_url, pdf_url, reason)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user["id"], title, author, genre or None, description or None,
                    cover_image, read_url, listen_url, pdf_url, reason or None,
                ),
            )
            db.commit()
            flash(
                "Thanks! Your suggestion was sent to the librarians for review.",
                "success",
            )
            return redirect(url_for("dashboard"))

        for err in errors:
            flash(err, "danger")
    return render_template("suggest.html")


@app.route("/borrow/<int:book_id>", methods=["POST"])
@login_required
def borrow(book_id: int):
    user = current_user()
    db = get_db()
    book = db.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
    if not book:
        abort(404)

    already = db.execute(
        """
        SELECT 1 FROM borrowings
        WHERE user_id = ? AND book_id = ? AND returned_at IS NULL
        """,
        (user["id"], book_id),
    ).fetchone()
    if already:
        flash("You are already borrowing this book.", "warning")
        return redirect(url_for("book_detail", book_id=book_id))

    if available_copies(db, book_id) <= 0:
        flash("Sorry, no copies of this book are currently available.", "danger")
        return redirect(url_for("book_detail", book_id=book_id))

    due = datetime.utcnow() + timedelta(days=app.config["BORROW_DAYS"])
    db.execute(
        """
        INSERT INTO borrowings (user_id, book_id, due_at)
        VALUES (?, ?, ?)
        """,
        (user["id"], book_id, due.strftime("%Y-%m-%d %H:%M:%S")),
    )
    db.commit()
    flash(
        f"You borrowed '{book['title']}'. Please return it by {due.strftime('%b %d, %Y')}.",
        "success",
    )
    return redirect(url_for("dashboard"))


@app.route("/return/<int:borrowing_id>", methods=["POST"])
@login_required
def return_book(borrowing_id: int):
    user = current_user()
    db = get_db()
    borrowing = db.execute(
        "SELECT * FROM borrowings WHERE id = ? AND user_id = ?",
        (borrowing_id, user["id"]),
    ).fetchone()
    if not borrowing or borrowing["returned_at"]:
        abort(404)
    db.execute(
        "UPDATE borrowings SET returned_at = CURRENT_TIMESTAMP WHERE id = ?",
        (borrowing_id,),
    )
    db.commit()
    flash("Book returned. Thanks!", "success")
    return redirect(url_for("dashboard"))


@app.route("/save/<int:book_id>", methods=["POST"])
@login_required
def save_book(book_id: int):
    user = current_user()
    db = get_db()
    existing = db.execute(
        "SELECT 1 FROM saved_books WHERE user_id = ? AND book_id = ?",
        (user["id"], book_id),
    ).fetchone()
    if existing:
        db.execute(
            "DELETE FROM saved_books WHERE user_id = ? AND book_id = ?",
            (user["id"], book_id),
        )
        flash("Removed from your favorites.", "info")
    else:
        db.execute(
            "INSERT INTO saved_books (user_id, book_id) VALUES (?, ?)",
            (user["id"], book_id),
        )
        flash("Added to your favorites.", "success")
    db.commit()
    return redirect(request.referrer or url_for("book_detail", book_id=book_id))


@app.route("/mark-read/<int:book_id>", methods=["POST"])
@login_required
def mark_read(book_id: int):
    user = current_user()
    db = get_db()
    if db.execute("SELECT 1 FROM books WHERE id = ?", (book_id,)).fetchone() is None:
        abort(404)
    existing = db.execute(
        "SELECT 1 FROM read_books WHERE user_id = ? AND book_id = ?",
        (user["id"], book_id),
    ).fetchone()
    if existing:
        db.execute(
            "DELETE FROM read_books WHERE user_id = ? AND book_id = ?",
            (user["id"], book_id),
        )
        flash("Marked as not read.", "info")
    else:
        db.execute(
            "INSERT INTO read_books (user_id, book_id) VALUES (?, ?)",
            (user["id"], book_id),
        )
        flash("Marked as read. Nice work!", "success")
    db.commit()
    return redirect(request.referrer or url_for("book_detail", book_id=book_id))


# ---------------------------------------------------------------------------
# Book reviews / comments
# ---------------------------------------------------------------------------
COMMENT_MAX_LEN = 2000


@app.route("/books/<int:book_id>/comments", methods=["POST"])
@login_required
def post_comment(book_id: int):
    """Add a top-level review or a reply to an existing comment."""
    db = get_db()
    if db.execute("SELECT 1 FROM books WHERE id = ?", (book_id,)).fetchone() is None:
        abort(404)

    body = (request.form.get("body") or "").strip()
    raw_parent = (request.form.get("parent_id") or "").strip()
    parent_id: int | None = None

    if raw_parent:
        try:
            parent_id = int(raw_parent)
        except ValueError:
            flash("Invalid reply target.", "danger")
            return redirect(url_for("book_detail", book_id=book_id))
        # The parent must belong to the same book and be a top-level comment
        # (we only allow one level of nesting to keep threads readable).
        parent = db.execute(
            "SELECT id, book_id, parent_id FROM book_comments WHERE id = ?",
            (parent_id,),
        ).fetchone()
        if parent is None or parent["book_id"] != book_id:
            flash("That comment no longer exists.", "warning")
            return redirect(url_for("book_detail", book_id=book_id))
        if parent["parent_id"] is not None:
            # Replying to a reply: re-anchor to the original parent.
            parent_id = parent["parent_id"]

    if not body:
        flash("Please write something before posting.", "danger")
        return redirect(url_for("book_detail", book_id=book_id))
    if len(body) > COMMENT_MAX_LEN:
        flash(f"Reviews are limited to {COMMENT_MAX_LEN} characters.", "danger")
        return redirect(url_for("book_detail", book_id=book_id))

    user = current_user()
    cur = db.execute(
        """
        INSERT INTO book_comments (book_id, user_id, parent_id, body)
        VALUES (?, ?, ?, ?)
        """,
        (book_id, user["id"], parent_id, body),
    )
    db.commit()
    new_id = cur.lastrowid
    flash("Reply posted." if parent_id else "Review posted.", "success")
    # Anchor back to the new comment so the user lands at their post.
    return redirect(url_for("book_detail", book_id=book_id) + f"#comment-{new_id}")


@app.route("/comments/<int:comment_id>/delete", methods=["POST"])
@login_required
def delete_comment(comment_id: int):
    """Soft-delete a comment. Allowed for the comment's author or any admin."""
    db = get_db()
    comment = db.execute(
        "SELECT id, book_id, user_id, deleted FROM book_comments WHERE id = ?",
        (comment_id,),
    ).fetchone()
    if comment is None:
        abort(404)

    user = current_user()
    is_owner = user["id"] == comment["user_id"]
    is_admin = bool(user["is_admin"])
    if not (is_owner or is_admin):
        abort(403)

    if comment["deleted"]:
        flash("This comment was already removed.", "info")
    else:
        db.execute(
            """
            UPDATE book_comments
            SET deleted = 1,
                deleted_by = ?,
                deleted_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (user["id"], comment_id),
        )
        db.commit()
        flash(
            "Comment removed by admin." if (is_admin and not is_owner) else "Comment removed.",
            "info",
        )
    target = url_for("book_detail", book_id=comment["book_id"])
    return redirect(f"{target}#comment-{comment_id}")


# ---------------------------------------------------------------------------
# Admin dashboard
# ---------------------------------------------------------------------------
def _admin_stats() -> dict:
    """Aggregate counts shared across every admin page (used by the sub-nav)."""
    db = get_db()
    return {
        "users": db.execute("SELECT COUNT(*) FROM users").fetchone()[0],
        "books": db.execute("SELECT COUNT(*) FROM books").fetchone()[0],
        "active_borrowings": db.execute(
            "SELECT COUNT(*) FROM borrowings WHERE returned_at IS NULL"
        ).fetchone()[0],
        "messages": db.execute("SELECT COUNT(*) FROM contact_messages").fetchone()[0],
        "pending_suggestions": db.execute(
            "SELECT COUNT(*) FROM book_suggestions WHERE status = 'pending'"
        ).fetchone()[0],
        "total_suggestions": db.execute(
            "SELECT COUNT(*) FROM book_suggestions"
        ).fetchone()[0],
    }


@app.route("/admin")
@admin_required
def admin_index():
    """Overview dashboard: stats + users + recent transactions + recent messages."""
    db = get_db()
    stats = _admin_stats()
    users_list = db.execute(
        "SELECT id, username, email, is_admin, created_at FROM users ORDER BY id"
    ).fetchall()
    transactions = db.execute(
        """
        SELECT br.id, u.username, b.title, br.borrowed_at, br.due_at, br.returned_at
        FROM borrowings br
        JOIN users u ON u.id = br.user_id
        JOIN books b ON b.id = br.book_id
        ORDER BY br.borrowed_at DESC
        LIMIT 50
        """
    ).fetchall()
    messages = db.execute(
        "SELECT * FROM contact_messages ORDER BY sent_at DESC LIMIT 20"
    ).fetchall()
    return render_template(
        "admin.html",
        stats=stats,
        users=users_list,
        transactions=transactions,
        messages=messages,
    )


@app.route("/admin/books")
@admin_required
def admin_books():
    """Dedicated page for managing the book catalogue (add / edit / delete)."""
    db = get_db()
    stats = _admin_stats()
    q = (request.args.get("q") or "").strip()
    if q:
        like = f"%{q}%"
        books_list = db.execute(
            """
            SELECT * FROM books
            WHERE title LIKE ? OR author LIKE ? OR genre LIKE ?
            ORDER BY id DESC
            """,
            (like, like, like),
        ).fetchall()
    else:
        books_list = db.execute("SELECT * FROM books ORDER BY id DESC").fetchall()
    return render_template(
        "admin_books.html",
        stats=stats,
        books=books_list,
        q=q,
    )


@app.route("/admin/suggestions")
@admin_required
def admin_suggestions():
    """Dedicated page for reviewing and acting on user book suggestions."""
    db = get_db()
    stats = _admin_stats()
    status_filter = (request.args.get("status") or "all").lower()
    valid = {"all", "pending", "approved", "rejected"}
    if status_filter not in valid:
        status_filter = "all"
    if status_filter == "all":
        suggestions = db.execute(
            """
            SELECT s.*, u.username AS suggested_by
            FROM book_suggestions s
            LEFT JOIN users u ON u.id = s.user_id
            ORDER BY
                CASE s.status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END,
                s.created_at DESC
            LIMIT 100
            """
        ).fetchall()
    else:
        suggestions = db.execute(
            """
            SELECT s.*, u.username AS suggested_by
            FROM book_suggestions s
            LEFT JOIN users u ON u.id = s.user_id
            WHERE s.status = ?
            ORDER BY s.created_at DESC
            LIMIT 100
            """,
            (status_filter,),
        ).fetchall()
    return render_template(
        "admin_suggestions.html",
        stats=stats,
        suggestions=suggestions,
        status_filter=status_filter,
    )


@app.route("/admin/suggestions/<int:suggestion_id>/approve", methods=["POST"])
@admin_required
def admin_suggestion_approve(suggestion_id: int):
    db = get_db()
    s = db.execute(
        "SELECT * FROM book_suggestions WHERE id = ?", (suggestion_id,)
    ).fetchone()
    if not s:
        abort(404)
    if s["status"] != "pending":
        flash("This suggestion has already been reviewed.", "warning")
        return redirect(url_for("admin_suggestions"))

    try:
        copies = max(0, int(request.form.get("total_copies", "1") or 1))
    except ValueError:
        copies = 1
    try:
        price = max(0.0, float(request.form.get("price", "0") or 0))
    except ValueError:
        price = 0.0

    cursor = db.execute(
        """
        INSERT INTO books (title, author, genre, description, cover_image,
                           read_url, listen_url, pdf_url, total_copies, price)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            s["title"],
            s["author"],
            s["genre"] or "General",
            s["description"] or "",
            s["cover_image"],
            s["read_url"],
            s["listen_url"],
            s["pdf_url"],
            copies,
            price,
        ),
    )
    new_book_id = cursor.lastrowid
    db.execute(
        """
        UPDATE book_suggestions
        SET status = 'approved',
            reviewed_at = CURRENT_TIMESTAMP,
            reviewed_by = ?,
            created_book_id = ?,
            admin_note = ?
        WHERE id = ?
        """,
        (
            current_user()["id"],
            new_book_id,
            request.form.get("admin_note", "").strip() or None,
            suggestion_id,
        ),
    )
    db.commit()
    flash(f"Suggestion approved — '{s['title']}' is now in the catalogue.", "success")
    return redirect(url_for("admin_suggestions"))


@app.route("/admin/suggestions/<int:suggestion_id>/reject", methods=["POST"])
@admin_required
def admin_suggestion_reject(suggestion_id: int):
    db = get_db()
    s = db.execute(
        "SELECT id, status FROM book_suggestions WHERE id = ?", (suggestion_id,)
    ).fetchone()
    if not s:
        abort(404)
    if s["status"] != "pending":
        flash("This suggestion has already been reviewed.", "warning")
        return redirect(url_for("admin_suggestions"))
    db.execute(
        """
        UPDATE book_suggestions
        SET status = 'rejected',
            reviewed_at = CURRENT_TIMESTAMP,
            reviewed_by = ?,
            admin_note = ?
        WHERE id = ?
        """,
        (
            current_user()["id"],
            request.form.get("admin_note", "").strip() or None,
            suggestion_id,
        ),
    )
    db.commit()
    flash("Suggestion rejected.", "info")
    return redirect(url_for("admin_suggestions"))


@app.route("/admin/suggestions/<int:suggestion_id>/delete", methods=["POST"])
@admin_required
def admin_suggestion_delete(suggestion_id: int):
    db = get_db()
    db.execute("DELETE FROM book_suggestions WHERE id = ?", (suggestion_id,))
    db.commit()
    flash("Suggestion deleted.", "info")
    return redirect(url_for("admin_suggestions"))


@app.route("/admin/books/new", methods=["GET", "POST"])
@admin_required
def admin_book_new():
    if request.method == "POST":
        data = _parse_book_form()
        if data:
            db = get_db()
            db.execute(
                """
                INSERT INTO books (title, author, genre, description, cover_image,
                                   read_url, listen_url, pdf_url, total_copies, price)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data["title"],
                    data["author"],
                    data["genre"],
                    data["description"],
                    data["cover_image"],
                    data["read_url"],
                    data["listen_url"],
                    data["pdf_url"],
                    data["total_copies"],
                    data["price"],
                ),
            )
            db.commit()
            flash("Book added.", "success")
            return redirect(url_for("admin_books"))
    return render_template("admin_book_form.html", book=None)


@app.route("/admin/books/<int:book_id>/edit", methods=["GET", "POST"])
@admin_required
def admin_book_edit(book_id: int):
    db = get_db()
    book = db.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
    if not book:
        abort(404)
    if request.method == "POST":
        data = _parse_book_form()
        if data:
            db.execute(
                """
                UPDATE books
                SET title = ?, author = ?, genre = ?, description = ?,
                    cover_image = ?, read_url = ?, listen_url = ?, pdf_url = ?,
                    total_copies = ?, price = ?
                WHERE id = ?
                """,
                (
                    data["title"],
                    data["author"],
                    data["genre"],
                    data["description"],
                    data["cover_image"],
                    data["read_url"],
                    data["listen_url"],
                    data["pdf_url"],
                    data["total_copies"],
                    data["price"],
                    book_id,
                ),
            )
            db.commit()
            flash("Book updated.", "success")
            return redirect(url_for("admin_books"))
    return render_template("admin_book_form.html", book=book)


@app.route("/admin/books/<int:book_id>/delete", methods=["POST"])
@admin_required
def admin_book_delete(book_id: int):
    db = get_db()
    db.execute("DELETE FROM books WHERE id = ?", (book_id,))
    db.commit()
    flash("Book deleted.", "info")
    return redirect(url_for("admin_books"))


@app.route("/admin/users/<int:user_id>/toggle-admin", methods=["POST"])
@admin_required
def admin_toggle_admin(user_id: int):
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not user:
        abort(404)
    if user["id"] == current_user()["id"]:
        flash("You can't change your own admin status.", "warning")
        return redirect(url_for("admin_index"))
    db.execute(
        "UPDATE users SET is_admin = ? WHERE id = ?",
        (0 if user["is_admin"] else 1, user_id),
    )
    db.commit()
    flash("User updated.", "success")
    return redirect(url_for("admin_index"))


@app.route("/admin/users/<int:user_id>/delete", methods=["POST"])
@admin_required
def admin_user_delete(user_id: int):
    if user_id == current_user()["id"]:
        flash("You can't delete your own account here.", "warning")
        return redirect(url_for("admin_index"))
    db = get_db()
    db.execute("DELETE FROM users WHERE id = ?", (user_id,))
    db.commit()
    flash("User deleted.", "info")
    return redirect(url_for("admin_index"))


def _parse_book_form() -> dict | None:
    title = request.form.get("title", "").strip()
    author = request.form.get("author", "").strip()
    genre = request.form.get("genre", "").strip()
    description = request.form.get("description", "").strip()
    cover_image = request.form.get("cover_image", "").strip() or None
    read_url = request.form.get("read_url", "").strip() or None
    listen_url = request.form.get("listen_url", "").strip() or None
    pdf_url = request.form.get("pdf_url", "").strip() or None
    try:
        total_copies = max(0, int(request.form.get("total_copies", "1")))
    except ValueError:
        total_copies = 1
    try:
        price = max(0.0, float(request.form.get("price", "0")))
    except ValueError:
        price = 0.0

    if not (title and author and genre):
        flash("Title, author, and genre are required.", "danger")
        return None

    return {
        "title": title,
        "author": author,
        "genre": genre,
        "description": description,
        "cover_image": cover_image,
        "read_url": read_url,
        "listen_url": listen_url,
        "pdf_url": pdf_url,
        "total_copies": total_copies,
        "price": price,
    }


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------
@app.errorhandler(404)
def not_found(_e):
    return render_template("404.html"), 404


@app.errorhandler(403)
def forbidden(_e):
    return render_template("404.html", message="You don't have access to this page."), 403


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------
init_db()
if __name__ == "__main__":
    init_db()
    app.run(host=HOST, port=PORT, debug=DEBUG)
