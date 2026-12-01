import os

import streamlit as st
import splitwise
from splitwise import Splitwise
from splitwise.exception import SplitwiseUnauthorizedException
from dotenv import load_dotenv

load_dotenv()


def initialize_session() -> splitwise.Splitwise:
    """Initializes and validates an authenticated Splitwise API client session.

    Args:
        None.

    Returns:
        An authenticated `splitwise.Splitwise` client instance if credentials
        are present and valid, or `None` if initialization or authentication
        fails.
    """
    consumer_key = os.getenv("SPLITWISE_CONSUMER_KEY")
    consumer_secret = os.getenv("SPLITWISE_CONSUMER_SECRET")
    api_key = os.getenv("SPLITWISE_API_KEY")

    if not (consumer_key and consumer_secret and api_key):
        st.warning("Missing Splitwise credentials in environment variables.")
        return None

    try:
        session = Splitwise(consumer_key, consumer_secret, api_key=api_key)
        session.getCurrentUser()
        return session
    except SplitwiseUnauthorizedException:
        st.error("Please check the API token or consumer key and secret.")
        return None
    except Exception as e:
        st.warning(f"Could not initialize Splitwise client: {e}")
        return None
