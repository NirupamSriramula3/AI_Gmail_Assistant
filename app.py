
import streamlit as st

from email_generator import generate_email

from gmail_service import (
    get_gmail_authorization_url,
    complete_gmail_authorization,
    get_gmail_credentials,
    send_email,
    disconnect_gmail,
)


st.set_page_config(
    page_title="AI Gmail Assistant",
    page_icon="📧",
    layout="centered",
)


st.title("📧 AI Gmail Assistant")

st.write(
    "Draft professional emails with AI, review the message, "
    "and send it through your own Gmail account."
)


# ---------------------------------------------------------
# 1. Google sign-in.
# ---------------------------------------------------------

if not st.user.is_logged_in:

    st.info(
        "Sign in with Google to use the Gmail Assistant."
    )

    if st.button(
        "Sign in with Google",
        use_container_width=True,
    ):
        st.login()

    st.stop()


user_email = st.user.get("email", "")

if not user_email:

    st.error(
        "Google did not provide an email address. "
        "Please sign in again."
    )

    st.stop()


st.caption(
    f"Signed in as: {user_email}"
)


# ---------------------------------------------------------
# 2. Handle Gmail OAuth callback.
# ---------------------------------------------------------

if "error" in st.query_params:

    st.error(
        f"Gmail authorization failed: {st.query_params.get('error')}"
    )

    st.query_params.clear()


elif "code" in st.query_params and "state" in st.query_params:

    authorization_code = st.query_params.get("code")

    oauth_state = st.query_params.get("state")

    with st.spinner(
        "Connecting your Gmail account..."
    ):

        try:

            success, message = complete_gmail_authorization(
                authorization_code,
                oauth_state,
                user_email,
            )

            if success:

                st.success(message)

            else:

                st.error(message)

        except Exception as error:

            st.error(
                f"Gmail connection failed: {error}"
            )

        st.query_params.clear()


# ---------------------------------------------------------
# 3. Gmail connection status.
# ---------------------------------------------------------

gmail_credentials = get_gmail_credentials(
    user_email
)


if gmail_credentials:

    st.success(
        "Gmail is connected and ready to send emails."
    )

    if st.button("Disconnect Gmail"):

        disconnect_gmail()

        st.rerun()


else:

    st.warning(
        "Gmail sending is not connected yet."
    )

    authorization_url = get_gmail_authorization_url(
        user_email
    )

    st.link_button(
        "Connect Gmail account",
        authorization_url,
        use_container_width=True,
    )


st.divider()


# ---------------------------------------------------------
# 4. Generate email using LangGraph.
# ---------------------------------------------------------

st.subheader("Create an email")


with st.form("email_generation_form"):

    user_instruction = st.text_area(
        "What email would you like to write?",
        placeholder=(
            "Example: Write an email to my manager requesting "
            "two days of leave next week."
        ),
        height=130,
    )

    tone = st.selectbox(
        "Choose the email tone",
        [
            "Professional",
            "Formal",
            "Friendly",
            "Polite",
            "Persuasive",
            "Concise",
        ],
    )

    generate_clicked = st.form_submit_button(
        "Generate email",
        use_container_width=True,
    )


if generate_clicked:

    if not user_instruction.strip():

        st.warning(
            "Please describe the email you want to write."
        )

    else:

        with st.spinner(
            "The LangGraph agent is preparing your email..."
        ):

            try:

                generated_subject, generated_body = generate_email(
                    user_instruction,
                    tone,
                )

                st.session_state["draft_subject"] = (
                    generated_subject
                )

                st.session_state["draft_body"] = (
                    generated_body
                )

                st.session_state["draft_ready"] = True

                st.success(
                    "Your email draft is ready."
                )

            except Exception as error:

                st.error(
                    f"Email generation failed: {error}"
                )


# ---------------------------------------------------------
# 5. Review and edit email.
# ---------------------------------------------------------

if st.session_state.get("draft_ready", False):

    st.divider()

    st.subheader(
        "Review and edit your email"
    )

    recipient = st.text_input(
        "Recipient email address",
        key="recipient_email",
        placeholder="recipient@example.com",
    )

    subject = st.text_input(
        "Email subject",
        key="draft_subject",
    )

    body = st.text_area(
        "Email body",
        key="draft_body",
        height=280,
    )

    st.caption(
        "You can edit both the subject and body before sending."
    )

    approval = st.checkbox(
        "I have reviewed this email and approve sending it."
    )

    can_send = bool(
        gmail_credentials
        and recipient.strip()
        and subject.strip()
        and body.strip()
        and approval
    )

    if st.button(
        "Send email",
        disabled=not can_send,
        use_container_width=True,
    ):

        with st.spinner(
            "Sending email through Gmail..."
        ):

            try:

                result = send_email(
                    recipient.strip(),
                    subject.strip(),
                    body,
                    user_email,
                )

                st.session_state["draft_ready"] = False

                st.success(
                    f"Email sent successfully. "
                    f"Gmail message ID: {result}"
                )

                st.rerun()

            except Exception as error:

                st.error(
                    f"Unable to send the email: {error}"
                )


st.divider()


# ---------------------------------------------------------
# 6. Sign out.
# ---------------------------------------------------------

if st.button("Sign out of the assistant"):

    disconnect_gmail()

    st.logout()
