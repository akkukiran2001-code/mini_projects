import os
import sqlite3
from contextlib import contextmanager
from dotenv import load_dotenv

load_dotenv()

DB_PATH = os.path.join(os.path.dirname(__file__), "myproject", "db.sqlite3")


def get_connection(connect_without_db: bool = False):
	# connect_without_db parameter retained for compatibility; SQLite uses a single file
	conn = sqlite3.connect(DB_PATH)
	conn.row_factory = sqlite3.Row
	# Ensure foreign keys are enforced
	conn.execute("PRAGMA foreign_keys = ON")
	return conn


@contextmanager
def get_db_cursor(dictionary: bool = True):
	connection = None
	try:
		connection = get_connection()
		cursor = connection.cursor()
		yield cursor
		connection.commit()
	finally:
		if connection:
			connection.close()


def fetch_all(query: str, params: tuple | None = None):
	with get_db_cursor() as cur:
		cur.execute(query, params or ())
		rows = cur.fetchall()
		return [dict(r) for r in rows]


def fetch_one(query: str, params: tuple | None = None):
	with get_db_cursor() as cur:
		cur.execute(query, params or ())
		row = cur.fetchone()
		return dict(row) if row is not None else None


def execute(query: str, params: tuple | None = None):
	with get_db_cursor() as cur:
		cur.execute(query, params or ())
		return cur.lastrowid


