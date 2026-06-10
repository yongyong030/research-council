"""
migrate_to_server.py — 임베디드 Qdrant(collection/) → 서버 Qdrant(:6333) 데이터 이전 (LLM-free).

임베디드(qdrant_client local)와 서버는 온디스크 포맷이 달라 같은 storage를 공유 못 한다
(단수 collection/ vs 복수 collections/). 벡터는 이미 있으므로 재임베딩 없이 복사만 한다.

전제: 서버는 *다른* storage 경로로 떠 있어야 함 (임베디드 path와 충돌 방지).

Usage:
    py scripts/migrate_to_server.py <embedded_path> <server_url>
    예: py scripts/migrate_to_server.py "C:/qdrant_storage" "http://127.0.0.1:6333"
"""
from __future__ import annotations

import contextlib
import sys

with contextlib.suppress(Exception):
    sys.stdout.reconfigure(encoding="utf-8")

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PointStruct

BATCH = 500


def migrate(embedded_path: str, server_url: str) -> None:
    src = QdrantClient(path=embedded_path)
    dst = QdrantClient(url=server_url)

    cols = [c.name for c in src.get_collections().collections]
    print(f"[migrate] source collections: {cols}")

    for name in cols:
        info = src.get_collection(name)
        # vector size/distance from source config
        vp = info.config.params.vectors
        size = vp.size if hasattr(vp, "size") else 1024
        dist = vp.distance if hasattr(vp, "distance") else Distance.COSINE

        existing = {c.name for c in dst.get_collections().collections}
        if name in existing:
            dst_count = dst.count(name).count
            if dst_count > 0:
                print(f"  [skip] {name}: already on server ({dst_count} pts)")
                continue
        else:
            dst.create_collection(name, vectors_config=VectorParams(size=size, distance=dist))
            print(f"  [create] {name} (size={size}, {dist})")

        offset = None
        moved = 0
        while True:
            points, offset = src.scroll(
                collection_name=name, limit=BATCH, offset=offset,
                with_payload=True, with_vectors=True,
            )
            if not points:
                break
            dst.upsert(
                collection_name=name,
                points=[PointStruct(id=p.id, vector=p.vector, payload=p.payload) for p in points],
            )
            moved += len(points)
            if offset is None:
                break
        print(f"  [done] {name}: {moved} points")

    print("\n[migrate] verify server:")
    for c in dst.get_collections().collections:
        print(f"  {c.name}: {dst.count(c.name).count}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("usage: migrate_to_server.py <embedded_path> <server_url>")
        raise SystemExit(1)
    migrate(sys.argv[1], sys.argv[2])
