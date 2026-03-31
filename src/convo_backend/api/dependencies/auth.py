from __future__ import annotations

"""
Authentication dependency helpers for API routes.

Why this file exists
--------------------
The backend needs a minimal, explicit way for routes to consume caller identity
that was already authenticated by an upstream layer such as:

- API gateway
- session middleware
- reverse proxy
- platform auth wrapper

Current MVP behavior
--------------------
This dependency does NOT authenticate credentials itself.
Instead, it expects trusted identity headers to already be present on the
request and converts them into a typed actor object.

This is still valuable because it prevents route handlers from trusting raw
caller-supplied account scope without any authenticated identity context.

Expected upstream headers
-------------------------
- X-Authenticated-User-Id
- X-Authenticated-Account-Id
- X-Authenticated-Role   (optional)

If your deployment uses different header names, adapt this file only.
"""

from dataclasses import dataclass
from typing import Annotated, Optional

from fastapi import Header, HTTPException, status


@dataclass(slots=True, frozen=True)
class AuthenticatedActor:
    """
    Authenticated caller context forwarded from a trusted upstream layer.

    Fields
    ------
    user_id:
        Authenticated user identifier.
    account_id:
        Authenticated account/workspace identifier.
    role:
        Optional authenticated role string forwarded by upstream auth.
    """

    user_id: str
    account_id: str
    role: Optional[str] = None


def get_authenticated_actor(
    x_authenticated_user_id: Annotated[
        Optional[str],
        Header(alias="X-Authenticated-User-Id"),
    ] = None,
    x_authenticated_account_id: Annotated[
        Optional[str],
        Header(alias="X-Authenticated-Account-Id"),
    ] = None,
    x_authenticated_role: Annotated[
        Optional[str],
        Header(alias="X-Authenticated-Role"),
    ] = None,
) -> AuthenticatedActor:
    """
    Build authenticated actor context from trusted upstream headers.

    Returns
    -------
    AuthenticatedActor
        Typed caller identity used by route/service authorization checks.

    Raises
    ------
    HTTPException
        401 if required auth headers are missing or blank.

    Notes
    -----
    This dependency assumes the request has already passed through an
    authentication layer that injects trusted identity headers.
    """
    user_id = (x_authenticated_user_id or "").strip()
    account_id = (x_authenticated_account_id or "").strip()
    role = (x_authenticated_role or "").strip() or None

    if not user_id or not account_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=(
                "Missing authenticated actor context. "
                "Expected upstream auth headers were not provided."
            ),
        )

    return AuthenticatedActor(
        user_id=user_id,
        account_id=account_id,
        role=role,
    )
