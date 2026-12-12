import asyncio
import hashlib
import json
from functools import lru_cache
from typing import Any
from uuid import UUID, uuid5

import numpy as np
import onnxruntime as ort  # type: ignore[import-untyped]  # Upstream ships a native extension without py.typed.
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from tokenizers import Tokenizer

from .assets import directory

SOURCES = {
    "Release checklist": "Every release candidate needs an owner and a regression report before promotion.",
    "Archive retention": "Synthetic logs remain in the warm archive for fourteen days. Older records require an archive ticket.",
    "Clock alignment": "Gateway timestamps are stored in UTC. Compare event generation time and ingestion time separately.",
    "Sensor calibration": "A calibration certificate identifies the sensor serial number and calibration date.",
    "Queue capacity": "The staging queue has a maximum depth of 400 jobs. Apply backpressure when capacity is exhausted.",
    "API versioning": "Breaking contract changes require a new major version. Backward-compatible additions retain the existing endpoint.",
    "Callback delivery policy": "Version two permits three retries after the initial callback attempt. A delivery receipt records the event timestamp and the observation timestamp separately.",
    "Payment status contract": "A callback is an observation at event time. A later API snapshot can legitimately show a newer payment status. Compare payment identifiers and observation times before assigning fault.",
    "Timeout incident runbook": "Compare configured upstream timeout with observed response latency. Correlation alone does not establish root cause. Check the configuration change history before proposing remediation.",
}


@lru_cache(maxsize=1)
def encoder() -> tuple[Tokenizer, ort.InferenceSession]:
    ort.disable_telemetry_events()
    tokenizer = Tokenizer.from_file(str(directory() / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=512)
    tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
    cfg = ort.SessionOptions()
    cfg.intra_op_num_threads = 2
    cfg.inter_op_num_threads = 1
    return tokenizer, ort.InferenceSession(
        str(directory() / "model.onnx"), sess_options=cfg, providers=["CPUExecutionProvider"]
    )


def encode(inputs: list[str], query: bool = False) -> list[str]:
    tokenizer, model = encoder()
    enc = tokenizer.encode_batch([("query: " if query else "passage: ") + x for x in inputs])
    ids = np.array([x.ids for x in enc], dtype=np.int64)
    mask = np.array([x.attention_mask for x in enc], dtype=np.int64)
    args = {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
    hidden = model.run(None, {i.name: args[i.name] for i in model.get_inputs()})[0]
    pooled = (hidden * mask[:, :, None]).sum(axis=1) / mask.sum(axis=1)[:, None]
    unit = pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-12)
    return [json.dumps(x.tolist(), separators=(",", ":")) for x in unit]


def chunks(content: str, size: int = 220, overlap: int = 32) -> list[str]:
    words = content.split()
    if not words or not 0 <= overlap < size:
        raise ValueError("Invalid document or chunking")
    result = []
    for start in range(0, len(words), size - overlap):
        result.append(" ".join(words[start : start + size]))
        if start + size >= len(words):
            break
    return result


async def ingest(
    db: AsyncSession, tenant: UUID, collection: str, title: str, content: str, size: int = 220
) -> list[str]:
    segments = chunks(content, size, min(32, size // 4))
    version = hashlib.sha256((str(size) + "\n" + content).encode()).hexdigest()[:16]
    ids = [str(uuid5(tenant, f"{collection}/{title}/{version}/{n}")) for n in range(len(segments))]
    vectors = await asyncio.to_thread(encode, segments)
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"{tenant}/{collection}/{title}"},
    )
    await db.execute(
        text(
            "UPDATE passages SET is_current=false WHERE tenant_id=:t AND collection=:c AND title=:title AND version<>:v AND is_current"
        ),
        {"t": tenant, "c": collection, "title": title, "v": version},
    )
    for n, (segment, vector) in enumerate(zip(segments, vectors, strict=True)):
        await db.execute(
            text("""INSERT INTO passages(tenant_id,id,collection,title,version,ordinal,content,embedding) VALUES(:t,:id,:c,:title,:v,:n,:s,CAST(:vec AS vector))
            ON CONFLICT(tenant_id,id) DO UPDATE SET is_current=true"""),
            {
                "t": tenant,
                "id": ids[n],
                "c": collection,
                "title": title,
                "v": version,
                "n": n,
                "s": segment,
                "vec": vector,
            },
        )
    return ids


async def seed(db: AsyncSession, tenant: UUID) -> None:
    for title, content in SOURCES.items():
        if not (
            await db.execute(
                text(
                    "SELECT 1 FROM passages WHERE tenant_id=:t AND collection='handbook' AND title=:s LIMIT 1"
                ),
                {"t": tenant, "s": title},
            )
        ).scalar():
            await ingest(db, tenant, "handbook", title, content)


async def search(
    db: AsyncSession,
    tenant: UUID,
    collection: str,
    query: str,
    k: int = 3,
    version: str | None = None,
) -> list[dict[str, Any]]:
    vector = (await asyncio.to_thread(encode, [query], True))[0]
    rows = await db.execute(
        text("""SELECT id::text AS source_id,title,version,ordinal,content AS excerpt,
        1-(embedding <=> CAST(:vec AS vector)) AS score FROM passages WHERE tenant_id=:t AND collection=:c
        AND ((CAST(:version AS text) IS NULL AND is_current) OR version=:version)
        ORDER BY embedding <=> CAST(:vec AS vector),id LIMIT :k"""),
        {"t": tenant, "c": collection, "vec": vector, "k": k, "version": version},
    )
    return [dict(r) for r in rows.mappings()]
