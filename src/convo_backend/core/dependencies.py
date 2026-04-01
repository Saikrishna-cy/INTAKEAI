"""
core.dependencies
=================

Central dependency injection module.

This module provides:

- Supabase client
- OpenAI client

All infrastructure dependencies must be resolved here,
never inside domain or service modules.

This makes the system testable and modular.
"""

import os
from functools import lru_cache
from supabase import create_client, Client
from openai import AsyncOpenAI


# ============================================================
# SUPABASE
# ============================================================

@lru_cache()
def get_supabase_client() -> Client:
    """
    Create and cache Supabase client.

    Environment variables required:
        SUPABASE_URL
        SUPABASE_SERVICE_KEY
    """

    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SERVICE_KEY")

    if not url or not key:
        raise RuntimeError("Supabase environment variables not set.")

    return create_client(url, key)


# ============================================================
# OPENAI
# ============================================================

@lru_cache()
def get_openai_client() -> AsyncOpenAI:
    """
    Create and cache OpenAI async client.

    Environment variable required:
        OPENAI_API_KEY
    """

    api_key = os.getenv("OPENAI_API_KEY")

    if not api_key:
        raise RuntimeError("OPENAI_API_KEY not set.")

    return AsyncOpenAI(api_key=api_key)