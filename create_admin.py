
from database.db_config import get_db_connection
from werkzeug.security import generate_password_hash
from getpass import getpass

connection = get_db_connection()
cursor = connection.cursor()

username = "admin"
password = getpass("Enter administrator password: ")
role = "Administrator"

password_hash = generate_password_hash(password)

cursor.execute(
    "SELECT user_id FROM users WHERE username = %s",
    (username,)
)

existing_user = cursor.fetchone()

if existing_user:
    print("Administrator account already exists.")
else:
    cursor.execute(
        """
        INSERT INTO users (username, password_hash, role)
        VALUES (%s, %s, %s)
        """,
        (username, password_hash, role)
    )

    connection.commit()
    print("Administrator account created successfully!")

cursor.close()
connection.close()
