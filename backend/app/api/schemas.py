from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from app.models.nutrition import AnalysisResult, Product
from app.models.user import UserProfile


Objective = Literal["weight_loss", "muscle_gain"]
CaptureStatus = Literal["found", "not_found", "insufficient"]


class ProfilePayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name_or_nickname: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=320)
    age_range: str | None = Field(default=None, max_length=40)
    objective: Objective
    declared_allergies: list[str] = Field(default_factory=list)
    avoided_ingredients: list[str] = Field(default_factory=list)
    food_preferences: list[str] = Field(default_factory=list)
    health_conditions: list[str] = Field(default_factory=list)
    onboarding_completed: bool = False

    @field_validator("email")
    @classmethod
    def validate_email_shape(cls, value: str) -> str:
        local_part, separator, domain = value.partition("@")
        if (
            not separator
            or not local_part
            or "@" in domain
            or "." not in domain
            or " " in value
        ):
            raise ValueError("email must be a valid email address")
        return value.lower()

    @field_validator(
        "declared_allergies",
        "avoided_ingredients",
        "food_preferences",
        "health_conditions",
    )
    @classmethod
    def validate_terms(cls, values: list[str]) -> list[str]:
        normalized = [value.strip() for value in values]
        if any(not value for value in normalized):
            raise ValueError("profile terms must not be empty")
        return normalized

    def to_domain(self) -> UserProfile:
        return UserProfile(
            name=self.name_or_nickname,
            email=self.email,
            age_range=self.age_range,
            goal=self.objective,
            allergies=self.declared_allergies,
            restrictions=self.avoided_ingredients,
            preferences=self.food_preferences,
            health_conditions=self.health_conditions,
            onboarding_completed=self.onboarding_completed,
        )


class RegisterPayload(ProfilePayload):
    password: SecretStr = Field(min_length=8, max_length=128)


class LoginPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    email: str = Field(min_length=3, max_length=320)
    password: SecretStr = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        local_part, separator, domain = value.partition("@")
        if (
            not separator
            or not local_part
            or "@" in domain
            or "." not in domain
            or " " in value
        ):
            raise ValueError("email must be a valid email address")
        return value.lower()


class RefreshPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    refresh_token: SecretStr = Field(min_length=32, max_length=256)


class PasswordResetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    email: str = Field(min_length=3, max_length=320)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        local_part, separator, domain = value.partition("@")
        if (
            not separator
            or not local_part
            or "@" in domain
            or "." not in domain
            or " " in value
        ):
            raise ValueError("email must be a valid email address")
        return value.lower()


class PasswordResetConfirm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: SecretStr = Field(min_length=32, max_length=256)
    new_password: SecretStr = Field(min_length=8, max_length=128)


class ProfileResponse(BaseModel):
    id: UUID
    name_or_nickname: str
    email: str
    age_range: str | None
    objective: Objective
    declared_allergies: list[str]
    avoided_ingredients: list[str]
    food_preferences: list[str]
    health_conditions: list[str] = Field(default_factory=list)
    onboarding_completed: bool

    @classmethod
    def from_domain(cls, profile: UserProfile) -> "ProfileResponse":
        return cls(
            id=profile.id,
            name_or_nickname=profile.name,
            email=profile.email,
            age_range=profile.age_range,
            objective=profile.goal,
            declared_allergies=profile.allergies,
            avoided_ingredients=profile.restrictions,
            food_preferences=profile.preferences,
            health_conditions=profile.health_conditions,
            onboarding_completed=profile.onboarding_completed,
        )


class EanCaptureRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    ean: str = Field(min_length=8, max_length=32, pattern=r"^[0-9]+$")
    request_id: UUID | None = None


class CaptureAnalysisResponse(BaseModel):
    capture_id: UUID
    source_status: CaptureStatus
    product: Product | None
    analysis: AnalysisResult | None
    request_id: UUID | None = None
    analysis_origin: str | None = None
    processing_status: str = "completed"


class CaptureHistoryResponse(BaseModel):
    capture_id: UUID
    captured_at: datetime
    ean: str | None
    source_status: CaptureStatus
    product: Product | None
    analysis: AnalysisResult | None
    request_id: UUID | None = None
    analysis_origin: str | None = None
    processing_status: str = "unlinked"


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: ProfileResponse


class CategoryOption(BaseModel):
    slug: str
    label: str


class RecommendedProductItem(BaseModel):
    product_id: UUID
    ean: str | None = None
    name: str
    brand: str | None = None
    category: str
    category_label: str
    similarity_score: float
    compatibility_percentage: int
    recommendation_percentage: int | None = None
    average_rating: float | None = None
    evaluations_count: int = 0
    final_score: float
    tags: list[str] = Field(default_factory=list)
    match_reasons: list[str] = Field(default_factory=list)
    disclaimer: str


class RecommendationsResponse(BaseModel):
    categories: list[CategoryOption]
    selected_category: str
    items: list[RecommendedProductItem]
    total: int


class ProductRatingPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating: int = Field(ge=1, le=5)
    recommends: bool | None = None


class ProductRatingResponse(BaseModel):
    product_id: UUID
    user_id: UUID
    rating: int
    recommends: bool | None = None
    average_rating: float
    recommendation_percentage: int | None = None
    evaluations_count: int
