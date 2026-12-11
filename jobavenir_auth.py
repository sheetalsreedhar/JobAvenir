"""
JobAvenir — Log in and Sign up pages, and account checks.

streamlit_app.py imports this module and uses five functions:
    get_signed_in_user(connection)   once per run, before the sidebar is drawn
    render_auth_page(connection, occupations)   draws the Log in / Sign up page
    open_auth_page(mode) / close_auth_page()     button callbacks
    sign_out()                                   button callback

Accounts are rows in app_users (is_demo = 0). Passwords are never stored:
app_users.password_hash holds a salted PBKDF2-SHA256 hash made with Python's
standard library, so no extra package is needed. The demo profiles loaded by
File 2 have no password hash and cannot log in.

The two columns this needs (password_hash, last_login_at) are created by the
current File 1. On an older database the Log in page adds them itself the
first time it opens (Part C of sql/JobAvenir_01_Create_Database_MySQL.sql
does the same from MySQL Workbench).

A log in lasts for the browser session: reloading the page signs you out,
because Streamlit keeps session_state only while the page stays open.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import re
import secrets
import time
from typing import Optional

import pandas as pd
import streamlit as st
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError


# =============================================================================
# SETTINGS
# =============================================================================
# 600,000 PBKDF2-SHA256 rounds is the OWASP recommendation. Checking one
# password takes a fraction of a second, which is fine for a log in and slow
# for anyone trying many guesses.
PBKDF2_ITERATIONS = 600_000
HASH_ALGORITHM = "pbkdf2_sha256"

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128
PASSWORD_RULES = "At least 8 characters, with at least one letter and one number."

# After this many wrong passwords in one browser session, wait before trying again.
MAX_FAILED_LOGINS = 5
LOCKOUT_SECONDS = 60

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# The two app_users columns accounts need, and how to add each one to a
# database built before 6 Dec 2026 (the same statements as File 1, Part C).
ACCOUNT_COLUMNS = {
    "password_hash": "ALTER TABLE app_users ADD COLUMN password_hash VARCHAR(255) NULL AFTER email",
    "last_login_at": "ALTER TABLE app_users ADD COLUMN last_login_at TIMESTAMP NULL AFTER created_at",
}

# session_state keys. ja_current_user, ja_authenticated_user_id, ja_auth_request
# and ja_page were already used by streamlit_app.py, so the names are kept.
KEY_USER_ID = "ja_authenticated_user_id"
KEY_USER = "ja_current_user"
KEY_AUTH_REQUEST = "ja_auth_request"      # "login" or "signup" while the page is open
KEY_PAGE = "ja_page"                      # the sidebar radio's key
KEY_NEXT_PAGE = "ja_next_page"            # page to open after a log in
KEY_FLASH = "ja_auth_flash"               # welcome message shown once after a log in
KEY_FAILURES = "ja_login_failures"
KEY_LOCKED_UNTIL = "ja_login_locked_until"
KEY_COLUMNS_READY = "ja_account_columns_ready"


class EmailTakenError(Exception):
    """An account with this email already exists."""


# =============================================================================
# PASSWORD HASHING
# =============================================================================
def hash_password(password: str) -> str:
    """Return 'pbkdf2_sha256$<rounds>$<salt>$<hash>' for storing in app_users.

    Example: hash_password("career2026") gives a 90-character string such as
    'pbkdf2_sha256$600000$Qm9...==$x7F...='. A new random salt is used every
    time, so the same password never gives the same stored value twice.
    """
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    salt_text = base64.b64encode(salt).decode("ascii")
    digest_text = base64.b64encode(digest).decode("ascii")
    return f"{HASH_ALGORITHM}${PBKDF2_ITERATIONS}${salt_text}${digest_text}"


def verify_password(password: str, stored_hash: Optional[str]) -> bool:
    """True when password matches a value made by hash_password()."""
    if not stored_hash:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 4 or parts[0] != HASH_ALGORITHM:
        return False
    try:
        rounds = int(parts[1])
        salt = base64.b64decode(parts[2])
        expected = base64.b64decode(parts[3])
    except (ValueError, binascii.Error):
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds)
    # compare_digest takes the same time whether the first or the last byte differs
    return hmac.compare_digest(actual, expected)


# =============================================================================
# CHECKS ON WHAT PEOPLE TYPE
# =============================================================================
def normalize_email(email: str) -> str:
    # Emails are stored in lower case, so Demo.A@Example.com and demo.a@example.com
    # are the same account and the UNIQUE key on app_users.email catches both.
    return email.strip().lower()


def sign_up_problems(display_name: str, email: str, password: str, confirm: str) -> list:
    """Return a list of messages; an empty list means the form is fine."""
    problems = []
    name = display_name.strip()
    if len(name) < 2 or len(name) > 100:
        problems.append("Enter a name between 2 and 100 characters.")

    clean_email = normalize_email(email)
    if len(clean_email) > 255 or not EMAIL_PATTERN.match(clean_email):
        problems.append("Enter a valid email address, for example name@example.com.")

    has_letter = False
    has_number = False
    for character in password:
        if character.isalpha():
            has_letter = True
        if character.isdigit():
            has_number = True
    if len(password) < MIN_PASSWORD_LENGTH or len(password) > MAX_PASSWORD_LENGTH:
        problems.append(f"The password must be {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters long.")
    elif not has_letter or not has_number:
        problems.append("The password needs at least one letter and one number.")
    elif password.lower() == clean_email:
        problems.append("Choose a password that is different from your email.")

    if password != confirm:
        problems.append("The two passwords do not match.")
    return problems


# =============================================================================
# DATABASE
# All writes use bound parameters (:email, :user_id ...), never string
# formatting, so text typed into the forms cannot change the SQL.
# =============================================================================
def account_columns_ready(connection) -> bool:
    """Make sure app_users has password_hash and last_login_at.

    A database built with the current File 1 already has both. On an older
    database the missing ones are added here, the first time anyone opens
    Log in or Sign up, with the same ALTER TABLE statements as File 1,
    Part C. No rows are changed. If the MySQL user is not allowed to alter
    tables, the error is raised and the page asks for File 1 instead.
    """
    try:
        if st.session_state.get(KEY_COLUMNS_READY):
            return True
    except Exception:
        pass                                # no session yet (called at start-up)
    with connection.session as session:
        rows = session.execute(text("""
            SELECT COLUMN_NAME FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = DATABASE()
              AND TABLE_NAME = 'app_users'
              AND COLUMN_NAME IN ('password_hash', 'last_login_at')
        """)).fetchall()
        present = set()
        for row in rows:
            present.add(str(row[0]).lower())
        for column_name, statement in ACCOUNT_COLUMNS.items():
            if column_name in present:
                continue
            try:
                session.execute(text(statement))
            except DBAPIError as error:
                # 1060 = duplicate column name: it exists already, nothing to do
                if getattr(error.orig, "args", [None])[0] != 1060:
                    raise
        session.commit()
    try:
        st.session_state[KEY_COLUMNS_READY] = True
    except Exception:
        pass
    return True


_COLUMNS_CHECKED = False


def ensure_account_columns(connection) -> bool:
    """Called on every run of streamlit_app.py; does real work only once.

    Adds password_hash and last_login_at to app_users if they are missing,
    so the Log in and Sign up pages always find them. The change is a normal,
    permanent ALTER TABLE on the existing table. After the first success it
    returns at once. A failure (MySQL down, no ALTER permission) is not
    remembered, so the next run tries again; the Log in page then shows the
    File 1 message.
    """
    global _COLUMNS_CHECKED
    if _COLUMNS_CHECKED:
        return True
    try:
        _COLUMNS_CHECKED = account_columns_ready(connection)
    except Exception as error:
        print(f"[JobAvenir] could not add the log-in columns to app_users: {error}", flush=True)
        return False
    return _COLUMNS_CHECKED


def create_account(connection, display_name: str, email: str, password: str,
                   target_occupation_id: Optional[str]) -> int:
    """Insert a new app_users row and return its user_id.

    Raises EmailTakenError when the email is already used (including a demo
    profile's email).
    """
    clean_email = normalize_email(email)
    password_hash = hash_password(password)
    with connection.session as session:
        existing = session.execute(
            text("SELECT user_id FROM app_users WHERE email = :email"),
            {"email": clean_email},
        ).first()
        if existing is not None:
            raise EmailTakenError(clean_email)
        try:
            result = session.execute(text("""
                INSERT INTO app_users
                    (display_name, email, password_hash, target_occupation_id, is_demo, last_login_at)
                VALUES
                    (:display_name, :email, :password_hash, :target_occupation_id, 0, CURRENT_TIMESTAMP)
            """), {
                "display_name": display_name.strip(),
                "email": clean_email,
                "password_hash": password_hash,
                "target_occupation_id": target_occupation_id or None,
            })
            session.commit()
        except IntegrityError as error:
            session.rollback()
            # 1062 = duplicate key: someone else used this email a moment ago
            if getattr(error.orig, "args", [None])[0] == 1062:
                raise EmailTakenError(clean_email) from error
            raise
        return int(result.lastrowid)


def check_login(connection, email: str, password: str) -> Optional[int]:
    """Return the user_id when the email and password match, otherwise None."""
    with connection.session as session:
        row = session.execute(text("""
            SELECT user_id, password_hash
            FROM app_users
            WHERE email = :email AND is_demo = 0
        """), {"email": normalize_email(email)}).first()

        if row is None or not row.password_hash:
            # Hash anyway, so an unknown email takes as long as a wrong password
            # and the page does not reveal which emails have accounts.
            hash_password(password)
            return None
        if not verify_password(password, row.password_hash):
            return None

        session.execute(
            text("UPDATE app_users SET last_login_at = CURRENT_TIMESTAMP WHERE user_id = :user_id"),
            {"user_id": int(row.user_id)},
        )
        session.commit()
        return int(row.user_id)


def load_user(connection, user_id: int) -> Optional[dict]:
    """The fields streamlit_app.py reads from current_user, or None."""
    with connection.session as session:
        row = session.execute(text("""
            SELECT u.user_id, u.display_name, u.email, u.target_occupation_id,
                   o.occupation_title AS target_occupation, u.created_at
            FROM app_users u
            LEFT JOIN occupations o ON o.occupation_id = u.target_occupation_id
            WHERE u.user_id = :user_id AND u.is_demo = 0
        """), {"user_id": int(user_id)}).mappings().first()
    if row is None:
        return None
    return {
        "user_id": int(row["user_id"]),
        "display_name": str(row["display_name"]),
        "email": str(row["email"]),
        "target_occupation_id": row["target_occupation_id"],
        "target_occupation": row["target_occupation"],
        "created_at": row["created_at"],
    }


# =============================================================================
# SESSION
# =============================================================================
def get_signed_in_user(connection) -> Optional[dict]:
    """Call once per run, before the sidebar radio is drawn.

    Returns the signed-in account as a dict, or None for a visitor.
    """
    user_id = st.session_state.get(KEY_USER_ID)
    if user_id is None:
        st.session_state.pop(KEY_USER, None)
        return None

    user = load_user(connection, int(user_id))
    if user is None:
        # The account was deleted in MySQL while this page was open
        sign_out()
        return None
    st.session_state[KEY_USER] = user

    # A widget's value can only be set before the widget is drawn in a run,
    # so the page chosen at log in is applied here, before the sidebar radio.
    next_page = st.session_state.pop(KEY_NEXT_PAGE, None)
    if next_page:
        st.session_state[KEY_PAGE] = next_page

    flash = st.session_state.pop(KEY_FLASH, None)
    if flash:
        st.toast(flash, icon="👋")
    return user


def _finish_sign_in(user_id: int, next_page: str, welcome: str) -> None:
    st.session_state[KEY_USER_ID] = int(user_id)
    st.session_state[KEY_NEXT_PAGE] = next_page
    st.session_state[KEY_FLASH] = welcome
    st.session_state.pop(KEY_AUTH_REQUEST, None)
    st.session_state.pop(KEY_FAILURES, None)
    st.session_state.pop(KEY_LOCKED_UNTIL, None)


def sign_out() -> None:
    for key in [KEY_USER_ID, KEY_USER, KEY_AUTH_REQUEST, KEY_NEXT_PAGE]:
        st.session_state.pop(key, None)
    # Point the sidebar radio at a page a visitor can see. Removing its key
    # instead leaves the radio with no selection after "My Profile"
    # disappears from the list, and its next change event would close the
    # Log in page by mistake.
    st.session_state[KEY_PAGE] = "Dashboard"


def open_auth_page(mode: str) -> None:
    st.session_state[KEY_AUTH_REQUEST] = "signup" if mode == "signup" else "login"


def close_auth_page() -> None:
    st.session_state.pop(KEY_AUTH_REQUEST, None)


def _seconds_locked() -> int:
    locked_until = float(st.session_state.get(KEY_LOCKED_UNTIL, 0))
    return max(0, int(round(locked_until - time.time())))


def _record_failed_login() -> None:
    failures = int(st.session_state.get(KEY_FAILURES, 0)) + 1
    if failures >= MAX_FAILED_LOGINS:
        st.session_state[KEY_LOCKED_UNTIL] = time.time() + LOCKOUT_SECONDS
        failures = 0
    st.session_state[KEY_FAILURES] = failures


# =============================================================================
# PAGES
# =============================================================================
def render_auth_page(connection, occupations: pd.DataFrame) -> None:
    """Draw the Log in or Sign up page in the main area."""
    mode = st.session_state.get(KEY_AUTH_REQUEST, "login")
    _, middle, _ = st.columns([1, 1.5, 1])
    with middle:
        try:
            account_columns_ready(connection)
        except Exception as error:
            st.error(
                "app_users needs two log-in columns (password_hash, last_login_at) and the app "
                "could not add them. Run sql/JobAvenir_01_Create_Database_MySQL.sql in MySQL "
                "Workbench (it is safe to run again; Part C adds the columns), then reload this page."
            )
            st.caption(f"Database error: {type(error).__name__}: {error.orig if hasattr(error, 'orig') else error}")
            st.button("← Back to the dashboard", on_click=close_auth_page, type="tertiary")
            return

        with st.container(border=True):
            if mode == "signup":
                _sign_up_form(connection, occupations)
            else:
                _log_in_form(connection)
        st.button("← Back to the dashboard", key="ja_auth_back", on_click=close_auth_page, type="tertiary")


def _log_in_form(connection) -> None:
    st.markdown("## Log in")
    st.caption("Welcome back. Log in to see your saved skills and your skill-gap analysis.")
    with st.form("ja_login_form", border=False):
        email = st.text_input("Email", placeholder="name@example.com", autocomplete="email")
        password = st.text_input("Password", type="password", autocomplete="current-password")
        submitted = st.form_submit_button("Log in", type="primary", width="stretch")

    if submitted:
        wait = _seconds_locked()
        if wait > 0:
            st.error(f"Too many wrong passwords. Try again in {wait} seconds.")
        elif not email.strip() or not password:
            st.error("Enter your email and your password.")
        else:
            try:
                with st.spinner("Checking your details..."):
                    user_id = check_login(connection, email, password)
            except Exception as error:
                st.error("Could not reach the accounts table. Check that MySQL is running.")
                st.caption(f"Database error: {type(error).__name__}")
                return
            if user_id is None:
                _record_failed_login()
                st.error("The email or password is incorrect.")
            else:
                user = load_user(connection, user_id)
                has_goal = user is not None and bool(user.get("target_occupation_id"))
                name = user["display_name"] if user else ""
                _finish_sign_in(
                    user_id,
                    next_page="Profile Analysis" if has_goal else "My Profile",
                    welcome=f"Welcome back, {name}!",
                )
                st.rerun()

    st.button(
        "New to JobAvenir? Create an account",
        key="ja_auth_to_signup", on_click=open_auth_page, args=("signup",), type="tertiary",
    )


def _sign_up_form(connection, occupations: pd.DataFrame) -> None:
    st.markdown("## Create your account")
    st.caption("Save your skills and compare them with what your target career needs.")

    # Target occupation is optional; the list is searchable by typing.
    titles = {}
    for _, occupation in occupations.sort_values("occupation_title").iterrows():
        titles[str(occupation["occupation_id"])] = str(occupation["occupation_title"])
    occupation_ids = list(titles)

    def occupation_label(occupation_id: str) -> str:
        return titles.get(occupation_id, occupation_id)

    with st.form("ja_signup_form", border=False):
        display_name = st.text_input("Your name", max_chars=100, placeholder="First name")
        email = st.text_input("Email", max_chars=255, placeholder="name@example.com", autocomplete="email")
        password = st.text_input("Password", type="password", autocomplete="new-password")
        confirm = st.text_input("Confirm password", type="password", autocomplete="new-password")
        target_occupation_id = st.selectbox(
            "Target occupation (optional)",
            options=occupation_ids,
            index=None,
            format_func=occupation_label,
            placeholder="Type to search, or leave empty",
        )
        st.caption(PASSWORD_RULES)
        submitted = st.form_submit_button("Create account", type="primary", width="stretch")

    if submitted:
        problems = sign_up_problems(display_name, email, password, confirm)
        if problems:
            st.error("\n".join("- " + problem for problem in problems))
        else:
            try:
                with st.spinner("Creating your account..."):
                    user_id = create_account(connection, display_name, email, password, target_occupation_id)
            except EmailTakenError:
                st.error("An account with this email already exists. Log in instead.")
            except Exception as error:
                st.error("Could not create the account. Check that MySQL is running and try again.")
                st.caption(f"Database error: {type(error).__name__}")
            else:
                _finish_sign_in(
                    user_id,
                    next_page="My Profile",
                    welcome=f"Welcome to JobAvenir, {display_name.strip()}! Add your skills to get started.",
                )
                st.rerun()

    st.caption("Your password is stored only as a salted hash, never as plain text.")
    st.button(
        "Already have an account? Log in",
        key="ja_auth_to_login", on_click=open_auth_page, args=("login",), type="tertiary",
    )
