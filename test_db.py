"""Standalone database check. Run:  python test_db.py

Uses the same connection settings as the app (database.py: server, driver, database),
so there is only ONE place to change them (see DB_SERVER / DB_DRIVER / DB_NAME in README.md).
If this prints a red cross, the problem is ODBC / SQL Server, not the Flask code.
"""
from werkzeug.security import generate_password_hash

from database import get_db_connection, POSTGRES


def test_connection():
    print("Database:", "PostgreSQL" if POSTGRES else "SQL Server")
    conn = get_db_connection()
    if not conn:
        raise ConnectionError("❌ Could not connect to the database (see the error printed above)")

    try:
        cursor = conn.cursor()
        for label, table in (("Users", "[User]"), ("Movies", "Movie"),
                             ("Cinemas", "Cinema"), ("Sessions", "[Session]"),
                             ("Seats", "Seat"), ("Tickets", "Ticket")):
            cursor.execute(f"SELECT COUNT(*) FROM {table}")
            print(f"✅ {label} in database: {cursor.fetchone()[0]}")
    finally:
        conn.close()


def test_user_creation():
    """Insert a throw-away user, then delete it again."""
    import os
    if os.getenv('CINEMA_TEST_DB')!='1' or os.getenv('DB_NAME')!='cinema_test':
        return
    conn = get_db_connection()
    if not conn:
        raise ConnectionError("❌ Could not connect to the database (see the error printed above)")

    try:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO [User] (Username, Password, Role, Email, FirstName, LastName)
            VALUES (?, ?, 'Customer', NULL, 'Test', 'User')
        """, ("test_user_123", generate_password_hash("secret123")))
        conn.rollback()
        print("✅ Test insert rolled back")
    finally:
        conn.close()


if __name__ == "__main__":
    test_connection()
    test_user_creation()
