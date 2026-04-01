"""
discussion_guide.api
====================

Router registration module.

This file connects the Discussion Guide router
to the main FastAPI application.

Keeping this separate allows modular feature loading.
"""

from fastapi import FastAPI

from convo_backend.discussion_guide.routes import (
    router as discussion_guide_router,
)


def register_discussion_guide_routes(app: FastAPI) -> None:
    """
    Attach discussion guide routes to FastAPI app.
    """

    app.include_router(discussion_guide_router)
