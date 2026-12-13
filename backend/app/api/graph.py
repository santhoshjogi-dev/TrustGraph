"""Knowledge graph data endpoint (Stage 5).

    GET /api/graph    nodes (unified customers, source records) + edges (memberships,
                      stored candidate pairs)

The graph is assembled ONLY from data that actually exists in the database:
- customer nodes: unified_customers rows (active by default)
- record nodes:   profile members' source records
- member edges:   profile_members rows (record -> profile)
- candidate edges: match_candidates rows (record -> record, with score/band/status)

No relationship is inferred beyond those rows. Layout (positions) is the
frontend's job; this endpoint returns topology plus display metadata.
"""

import json
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session, joinedload

from ..database import get_db
from ..models import MatchCandidate, ProfileMember, SourceRecord, UnifiedCustomer
from ..schemas import (
    GraphData,
    GraphEdge,
    GraphNode,
    GraphResponse,
)

router = APIRouter(prefix="/api/graph", tags=["Knowledge Graph"])


def _load_json(text: str | None, fallback: Any) -> Any:
    if not text:
        return fallback
    try:
        return json.loads(text)
    except json.JSONDecodeError:  # pragma: no cover - defensive branch
        return fallback


@router.get(
    "",
    response_model=GraphResponse,
    summary="Knowledge graph nodes and edges derived from real database rows",
)
def knowledge_graph(
    include_records: bool = Query(
        default=True,
        description="Include source-record nodes (members) in addition to customer nodes",
    ),
    customer_id: int | None = Query(
        default=None,
        description="Focus the graph on one unified customer (its members and candidates)",
    ),
    session: Session = Depends(get_db),
) -> GraphResponse:
    customer_query = session.query(UnifiedCustomer).filter(
        UnifiedCustomer.status == "active"
    )
    if customer_id is not None:
        customer_query = customer_query.filter(UnifiedCustomer.id == customer_id)
    customers = customer_query.all()

    nodes: list[GraphNode] = []
    edges: list[GraphEdge] = []
    customer_node_ids: set[str] = set()
    displayed_record_ids: set[int] = set()  # record ids that have a node

    for profile in customers:
        node_id = f"customer-{profile.id}"
        customer_node_ids.add(node_id)
        nodes.append(
            GraphNode(
                id=node_id,
                kind="customer",
                label=profile.canonical_name,
                customer_id=profile.id,
                status=profile.status,
                member_count=len(profile.members),
            )
        )

    if include_records:
        member_rows = (
            session.query(ProfileMember)
            .join(
                UnifiedCustomer,
                ProfileMember.unified_customer_id == UnifiedCustomer.id,
            )
            .options(joinedload(ProfileMember.source_record).joinedload(SourceRecord.import_batch))
            .filter(UnifiedCustomer.status == "active")
        )
        if customer_id is not None:
            member_rows = member_rows.filter(
                ProfileMember.unified_customer_id == customer_id
            )
        for member in member_rows.all():
            record = member.source_record
            record_node_id = f"record-{record.id}"
            displayed_record_ids.add(record.id)
            nodes.append(
                GraphNode(
                    id=record_node_id,
                    kind="record",
                    label=record.normalized_company_name
                    or record.source_record_identifier,
                    record_id=record.id,
                    batch_identifier=(
                        record.import_batch.batch_identifier
                        if record.import_batch is not None
                        else None
                    ),
                )
            )
            edges.append(
                GraphEdge(
                    id=f"member-{record.id}-{member.unified_customer_id}",
                    source=record_node_id,
                    target=f"customer-{member.unified_customer_id}",
                    kind="member",
                )
            )

    # Candidate edges between displayed records (real stored candidates only).
    if include_records and displayed_record_ids:
        candidate_query = (
            session.query(MatchCandidate)
            .options(
                joinedload(MatchCandidate.source_record),
                joinedload(MatchCandidate.candidate_record),
            )
            .filter(MatchCandidate.candidate_record_id.isnot(None))
        )
        for candidate in candidate_query.all():
            id_a = candidate.source_record_id
            id_b = candidate.candidate_record_id
            if id_a in displayed_record_ids and id_b in displayed_record_ids:
                edges.append(
                    GraphEdge(
                        id=f"candidate-{candidate.id}",
                        source=f"record-{id_a}",
                        target=f"record-{id_b}",
                        kind="candidate",
                        score=candidate.confidence_score,
                        band=candidate.band,
                        decision_status=candidate.decision_status,
                    )
                )
    elif not include_records:
        # Customer-to-customer candidate edges derived from stored record pairs:
        # both records' memberships map the pair onto two customers. Only real
        # stored candidates are used; nothing is inferred beyond them.
        member_rows = (
            session.query(ProfileMember)
            .filter(ProfileMember.unified_customer_id.in_([profile.id for profile in customers]))
            .all()
        )
        record_map = {
            member.source_record_id: member.unified_customer_id for member in member_rows
        }
        candidate_query = session.query(MatchCandidate).filter(
            MatchCandidate.candidate_record_id.isnot(None)
        )
        seen_pairs: set[tuple[int, int]] = set()
        for candidate in candidate_query.all():
            id_a = candidate.source_record_id
            id_b = candidate.candidate_record_id
            if id_a in record_map and id_b in record_map:
                customer_a = record_map[id_a]
                customer_b = record_map[id_b]
                if customer_a == customer_b:
                    continue
                pair_key = (min(customer_a, customer_b), max(customer_a, customer_b))
                if pair_key in seen_pairs:
                    continue
                seen_pairs.add(pair_key)
                source_id = f"customer-{pair_key[0]}"
                target_id = f"customer-{pair_key[1]}"
                if source_id in customer_node_ids and target_id in customer_node_ids:
                    edges.append(
                        GraphEdge(
                            id=f"customer-candidate-{pair_key[0]}-{pair_key[1]}",
                            source=source_id,
                            target=target_id,
                            kind="candidate",
                            score=candidate.confidence_score,
                            band=candidate.band,
                            decision_status=candidate.decision_status,
                        )
                    )

    return GraphResponse(
        success=True,
        data=GraphData(nodes=nodes, edges=edges),
    )

