
import base64
import re
import secrets
from email.message import EmailMessage

import streamlit as st

from itsdangerous import (
    URLSafeTimedSerializer,
    BadSignature,
    SignatureExpired,
)

from google_auth_oauthlib.flow import Flow
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google.oauth2 import id_token
from googleapiclient.discovery import build


GMAIL_SCOPES = [
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
    "https://www.googleapis.com/auth/gmail.send",
]


# ---------------------------------------------------------
# 1. Create and validate signed OAuth state.
# ---------------------------------------------------------

def get_state_serializer():
    return URLSafeTimedSerializer(
        secret_key=st.secrets["auth"]["cookie_secret"],
        salt="ai-gmail-assistant-oauth",
    )


def create_signed_state(user_email: str) -> str:
    serializer = get_state_serializer()

    state_data = {
        "user_email": user_email.lower(),
        "nonce": secrets.token_urlsafe(32),
    }

    return serializer.dumps(state_data)


def validate_signed_state(state: str, user_email: str) -> bool:
    serializer = get_state_serializer()

    try:
        state_data = serializer.loads(
            state,
            max_age=600,
        )

    except (BadSignature, SignatureExpired):
        return False

    return (
        state_data.get("user_email", "").lower()
        == user_email.lower()
        and bool(state_data.get("nonce"))
    )


# ---------------------------------------------------------
# 2. Create Google Gmail OAuth flow.
# ---------------------------------------------------------

def create_gmail_flow(state=None):

    client_config = {
        "web": {
            "client_id": st.secrets["auth"]["client_id"],
            "client_secret": st.secrets["auth"]["client_secret"],
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [
                st.secrets["google"]["redirect_uri"]
            ],
        }
    }

    flow = Flow.from_client_config(
        client_config,
        scopes=GMAIL_SCOPES,
        redirect_uri=st.secrets["google"]["redirect_uri"],
        state=state,
        autogenerate_code_verifier=False,
    )

    return flow


# ---------------------------------------------------------
# 3. Generate Gmail authorization URL.
# ---------------------------------------------------------

def get_gmail_authorization_url(user_email: str) -> str:

    signed_state = create_signed_state(user_email)

    flow = create_gmail_flow(
        state=signed_state,
    )

    authorization_url, returned_state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
        login_hint=user_email,
    )

    return authorization_url


# ---------------------------------------------------------
# 4. Complete Gmail authorization after Google redirects.
# ---------------------------------------------------------

def complete_gmail_authorization(
    authorization_code: str,
    state: str,
    user_email: str,
):

    # Validate the signed state.
    if not validate_signed_state(state, user_email):
        return False, "Invalid or expired Gmail authorization request."

    # Recreate the OAuth flow.
    flow = create_gmail_flow(
        state=state,
    )

    # Exchange authorization code for credentials.
    flow.fetch_token(
        code=authorization_code,
    )

    credentials = flow.credentials

    # Verify Google identity.
    if not credentials.id_token:
        return False, "Google did not return an identity token."

    identity = id_token.verify_oauth2_token(
        credentials.id_token,
        Request(),
        st.secrets["auth"]["client_id"],
    )

    authorized_email = identity.get("email", "").lower()
    email_verified = identity.get("email_verified", False)

    if not email_verified or authorized_email != user_email.lower():

        return False, (
            "Please authorize Gmail using the same Google account "
            "that you used to sign in to this assistant."
        )

    # Save credentials in the current Streamlit session.
    st.session_state["gmail_credentials"] = credentials

    st.session_state["gmail_connected_email"] = (
        authorized_email
    )

    return True, f"Gmail connected successfully for {user_email}."


# ---------------------------------------------------------
# 5. Retrieve Gmail credentials.
# ---------------------------------------------------------

def get_gmail_credentials(user_email: str):

    connected_email = st.session_state.get(
        "gmail_connected_email"
    )

    if connected_email != user_email.lower():
        return None

    credentials = st.session_state.get(
        "gmail_credentials"
    )

    if credentials is None:
        return None

    if credentials.expired:

        if credentials.refresh_token:

            credentials.refresh(Request())

            st.session_state["gmail_credentials"] = credentials

        else:
            return None

    return credentials


# ---------------------------------------------------------
# 6. Send email through Gmail API.
# ---------------------------------------------------------

def send_email(
    recipient: str,
    subject: str,
    body: str,
    user_email: str,
):

    credentials = get_gmail_credentials(user_email)

    if credentials is None:
        raise ValueError(
            "Gmail is not connected. Please connect again."
        )

    if not re.fullmatch(
        r"[^@\s]+@[^@\s]+\.[^@\s]+",
        recipient,
    ):
        raise ValueError(
            "Please enter a valid recipient email address."
        )

    if "\n" in subject or "\r" in subject:
        raise ValueError(
            "The email subject contains invalid line breaks."
        )

    message = EmailMessage()

    message["To"] = recipient
    message["Subject"] = subject

    message.set_content(body)

    encoded_message = base64.urlsafe_b64encode(
        message.as_bytes()
    ).decode("utf-8")

    gmail_service = build(
        "gmail",
        "v1",
        credentials=credentials,
        cache_discovery=False,
    )

    sent_message = gmail_service.users().messages().send(
        userId="me",
        body={
            "raw": encoded_message,
        },
    ).execute()

    return sent_message.get("id", "Sent")


# ---------------------------------------------------------
# 7. Disconnect Gmail.
# ---------------------------------------------------------

def disconnect_gmail():

    st.session_state.pop(
        "gmail_credentials",
        None,
    )

    st.session_state.pop(
        "gmail_connected_email",
        None,
    )
