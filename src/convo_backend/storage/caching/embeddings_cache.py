import os
import hashlib
from typing import List, Dict, Tuple
import asyncio
import logging

from supabase import create_client, Client

from ...embeddings.config import EmbeddingConfig
from ...embeddings.factory import EmbeddingProviderFactory

logger = logging.getLogger("embeddings-cache")

# Shared Supabase client — reused across calls to avoid creating a new HTTP
# connection pool on every embedding cache lookup.
_SHARED_SUPABASE: "Client | None" = None

def _get_supabase() -> Client:
    global _SHARED_SUPABASE
    if _SHARED_SUPABASE is None:
        url = os.getenv("SUPABASE_URL")
        key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        _SHARED_SUPABASE = create_client(url, key)
    return _SHARED_SUPABASE


def _checksum(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


async def get_or_create_question_embeddings(
    study_id: str,
    target_language: str,
    questions: List[Dict],
) -> Tuple[List[List[float]], str, str]:
    """
    Fetch cached embeddings for the given study+language and set of questions.
    Compute and upsert any missing or outdated (checksum mismatch) embeddings.

    Returns a tuple: (embeddings_in_order, provider_name, model_name)
    """
    # Build provider (we'll use it only for missing ones)
    config = EmbeddingConfig.from_env()
    provider = EmbeddingProviderFactory.create_provider(config)
    await provider.initialize()

    provider_name = getattr(provider, "get_provider_name", lambda: config.provider_type)()
    model_name = getattr(provider, "model_name", None) or (
        config.openai_model_name if config.provider_type == "openai" else config.local_model_name
    )

    supabase = _get_supabase()

    # Assemble IDs and checksums
    q_ids = []
    checksums = {}
    text_by_id = {}
    for q in questions:
        qid = q.get("id")
        text = q.get("question", "")
        if not qid:
            # Skip entries without ids (shouldn't happen in normal flow)
            continue
        q_ids.append(qid)
        text_by_id[qid] = text
        checksums[qid] = _checksum(text)

    embeddings_by_id: Dict[str, List[float]] = {}

    if q_ids:
        # Fetch existing cache rows
        resp = supabase.table("studies_questions_embeddings").select(
            "question_id, text_checksum, embedding"
        ).eq("study_id", study_id).eq("target_language", target_language).eq("model", model_name).in_("question_id", q_ids).execute()

        existing = {row["question_id"]: row for row in (resp.data or [])}

        # Determine which are missing or stale
        missing_ids = []
        for qid in q_ids:
            row = existing.get(qid)
            if row and row.get("text_checksum") == checksums[qid]:
                embeddings_by_id[qid] = row.get("embedding")
            else:
                missing_ids.append(qid)

        if missing_ids:
            # Compute embeddings for missing/stale items
            texts = [text_by_id[qid] for qid in missing_ids]
            logger.info(f"[EmbCache] Computing {len(missing_ids)} missing embeddings (provider={provider_name}, model={model_name})")
            vectors = await provider.embed_batch(texts)

            # Upsert rows back into cache
            rows = []
            for qid, vec in zip(missing_ids, vectors):
                rows.append({
                    "study_id": study_id,
                    "question_id": qid,
                    "target_language": target_language,
                    "provider": provider_name,
                    "model": model_name,
                    "text_checksum": checksums[qid],
                    "embedding": list(map(float, vec)),
                })

            try:
                supabase.table("studies_questions_embeddings").upsert(
                    rows,
                    on_conflict=("study_id,question_id,target_language,model"),
                ).execute()
            except Exception as e:
                logger.warning(f"[EmbCache] Upsert failed (will continue without cache write): {e}")

            # Merge into map
            for qid, vec in zip(missing_ids, vectors):
                embeddings_by_id[qid] = list(map(float, vec))

    # Build return list in the same order as questions
    embeddings_in_order: List[List[float]] = []
    for q in questions:
        qid = q.get("id")
        if not qid:
            # Fallback: if id missing, compute ad-hoc (rare)
            vec = await provider.embed_batch([q.get("question", "")])
            embeddings_in_order.append(list(map(float, vec[0])))
        else:
            cached = embeddings_by_id.get(qid)
            if cached is None:
                # Cache miss for a known-id question — compute and store ad-hoc
                logger.warning(f"[EmbCache] Cache miss for qid={qid}, computing ad-hoc")
                vec = await provider.embed_batch([q.get("question", "")])
                cached = list(map(float, vec[0]))
                embeddings_by_id[qid] = cached
            embeddings_in_order.append(cached)

    return embeddings_in_order, provider_name, model_name

