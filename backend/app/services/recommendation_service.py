"""Serviços de recomendação personalizada e avaliações de produtos com PostgreSQL."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.models import (
    AnalysisResultRecord,
    AnalysisVerdict,
    ProductCaptureRecord,
    ProductRatingRecord,
    ProductRecord,
    UserProfileRecord,
)
from app.db.session import get_session_factory
from app.services.database_service import product_to_domain, profile_to_domain
from app.services.recommendation_engine import (
    CANONICAL_CATEGORIES,
    ProductRatingStats,
    RankedRecommendation,
    normalize_category_slug,
    rank_recommendations,
)


@dataclass(frozen=True)
class RecommendationListOutcome:
    categories: list[dict[str, str]]
    selected_category: str
    items: list[RankedRecommendation]
    total: int


@dataclass(frozen=True)
class ProductRatingOutcome:
    product_id: str
    user_id: str
    rating: int
    recommends: bool | None
    average_rating: float
    recommendation_percentage: int | None
    evaluations_count: int


class RecommendationService:
    """Consulta o catálogo persistido e ranqueia recomendações híbridas para o perfil."""

    def __init__(self, session_factory=None) -> None:
        self.session_factory = session_factory or get_session_factory()

    def recommend(
        self,
        user_id: str | UUID,
        *,
        category: str | None = None,
        limit: int = 20,
        offset: int = 0,
        exclude_scanned: bool = False,
    ) -> RecommendationListOutcome:
        uid = UUID(str(user_id))
        selected_category = (
            normalize_category_slug(category) if category and category.strip() else "todos"
        )

        with self.session_factory() as session:
            profile_record = session.get(UserProfileRecord, uid)
            if profile_record is None:
                raise LookupError(f"User profile {uid} was not found")
            profile = profile_to_domain(profile_record)

            product_stmt = select(ProductRecord)
            if selected_category != "todos":
                product_stmt = product_stmt.where(ProductRecord.category == selected_category)
            product_records = list(session.scalars(product_stmt))

            avoided_ids = {
                str(pid)
                for pid in session.scalars(
                    select(AnalysisResultRecord.product_id).where(
                        AnalysisResultRecord.user_id == uid,
                        AnalysisResultRecord.verdict == AnalysisVerdict.AVOID,
                    )
                )
            }

            excluded_ids: set[str] | None = None
            if exclude_scanned:
                excluded_ids = {
                    str(pid)
                    for pid in session.scalars(
                        select(ProductCaptureRecord.product_id).where(
                            ProductCaptureRecord.user_id == uid,
                            ProductCaptureRecord.product_id.is_not(None),
                        )
                    )
                }

            ratings_map = self._load_rating_stats(
                session, [record.id for record in product_records]
            )

        candidates = [product_to_domain(record) for record in product_records]
        ranked = rank_recommendations(
            profile,
            candidates,
            ratings_by_product_id=ratings_map,
            avoided_product_ids=avoided_ids,
            excluded_product_ids=excluded_ids,
            category=selected_category,
        )
        paged = ranked[offset : offset + limit]
        return RecommendationListOutcome(
            categories=[{"slug": slug, "label": label} for slug, label in CANONICAL_CATEGORIES],
            selected_category=selected_category,
            items=paged,
            total=len(ranked),
        )

    @staticmethod
    def _load_rating_stats(session, product_ids: list[UUID]) -> dict[str, ProductRatingStats]:
        if not product_ids:
            return {}
        statement = (
            select(
                ProductRatingRecord.product_id,
                func.count(ProductRatingRecord.id),
                func.avg(ProductRatingRecord.rating),
                func.sum(case((ProductRatingRecord.recommends.is_(True), 1), else_=0)),
                func.sum(case((ProductRatingRecord.recommends.is_not(None), 1), else_=0)),
            )
            .where(ProductRatingRecord.product_id.in_(product_ids))
            .group_by(ProductRatingRecord.product_id)
        )
        stats: dict[str, ProductRatingStats] = {}
        for product_id, count, avg_rating, pos_rec, total_rec in session.execute(statement):
            stats[str(product_id)] = ProductRatingStats(
                evaluations_count=int(count or 0),
                average_rating=float(avg_rating) if avg_rating is not None else None,
                positive_recommends=int(pos_rec or 0),
                total_recommends=int(total_rec or 0),
            )
        return stats


class ProductRatingService:
    """Persiste avaliações de produtos enviadas pelos usuários (nota 1..5 e recomenda)."""

    def __init__(self, session_factory=None) -> None:
        self.session_factory = session_factory or get_session_factory()

    def upsert_rating(
        self,
        user_id: str | UUID,
        product_id: str | UUID,
        *,
        rating: int,
        recommends: bool | None = None,
    ) -> ProductRatingOutcome:
        if rating < 1 or rating > 5:
            raise ValueError("Rating must be between 1 and 5")

        uid = UUID(str(user_id))
        pid = UUID(str(product_id))

        with self.session_factory() as session, session.begin():
            if session.get(UserProfileRecord, uid) is None:
                raise LookupError(f"User profile {uid} was not found")
            if session.get(ProductRecord, pid) is None:
                raise LookupError(f"Product {pid} was not found")

            now = datetime.now(timezone.utc)
            statement = (
                pg_insert(ProductRatingRecord)
                .values(
                    user_id=uid,
                    product_id=pid,
                    rating=rating,
                    recommends=recommends,
                    created_at=now,
                    updated_at=now,
                )
                .on_conflict_do_update(
                    index_elements=[ProductRatingRecord.user_id, ProductRatingRecord.product_id],
                    set_={
                        "rating": rating,
                        "recommends": recommends,
                        "updated_at": now,
                    },
                )
            )
            session.execute(statement)
            session.flush()

            stats_map = RecommendationService._load_rating_stats(session, [pid])
            stats = stats_map.get(
                str(pid),
                ProductRatingStats(
                    evaluations_count=1,
                    average_rating=float(rating),
                    positive_recommends=1 if recommends is True else 0,
                    total_recommends=1 if recommends is not None else 0,
                ),
            )

        return ProductRatingOutcome(
            product_id=str(pid),
            user_id=str(uid),
            rating=rating,
            recommends=recommends,
            average_rating=round(stats.average_rating or float(rating), 2),
            recommendation_percentage=stats.recommendation_percentage,
            evaluations_count=stats.evaluations_count,
        )
