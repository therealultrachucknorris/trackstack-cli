"""Data models for TrackStack API responses."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Genre:
    id: str
    label: str
    value: str

    @classmethod
    def from_api(cls, data: dict) -> Genre:
        return cls(id=data["id"], label=data["label"], value=data["value"])


@dataclass
class Artist:
    id: str  # This is the inboxId used in all API calls
    name: str
    type: str  # ARTIST, LABEL, CURATOR
    genres: list[str]  # Genre value keys like TECH_HOUSE
    genre_labels: list[str] = field(default_factory=list)
    country: str | None = None
    city: str | None = None
    verified: bool = False
    average_review_time: str | None = None
    acceptance_rate: float = 0
    total_submissions: int = 0
    is_paused: bool = False
    is_private: bool = False
    instagram_handle: str | None = None
    spotify_artist_id: str | None = None
    follower_count: int | None = None  # Populated by external lookup

    @classmethod
    def from_discover(cls, data: dict) -> Artist:
        return cls(
            id=data["id"],
            name=data["name"],
            type=data.get("type", "ARTIST"),
            genres=data.get("genres", []),
            country=data.get("country"),
            city=data.get("city"),
            verified=data.get("verified", False),
            average_review_time=data.get("averageReviewTime"),
            acceptance_rate=data.get("acceptanceRate", 0),
            total_submissions=data.get("totalSubmissions", 0),
            instagram_handle=data.get("instagramHandle"),
            spotify_artist_id=data.get("spotifyArtistId"),
        )

    @classmethod
    def from_profile(cls, data: dict) -> Artist:
        genre_objects = data.get("genre", [])
        return cls(
            id=data["id"],
            name=data["name"],
            type=data.get("type", "ARTIST"),
            genres=[g["value"] for g in genre_objects],
            genre_labels=[g["label"] for g in genre_objects],
            country=data.get("country"),
            city=data.get("city"),
            verified=data.get("verified", False),
            average_review_time=data.get("averageReviewTime"),
            is_paused=data.get("isPaused", False),
            is_private=data.get("isPrivate", False),
            instagram_handle=data.get("instagramHandle"),
            spotify_artist_id=data.get("spotifyArtistId"),
        )

    @property
    def first_name(self) -> str:
        """Extract first name from artist name for message personalization."""
        name = self.name.strip()
        # If it looks like a single word / DJ name, use as-is
        if " " not in name:
            return name
        return name.split()[0]


@dataclass
class Track:
    id: str
    display_title: str
    duration: float
    genre_value: str | None = None
    genre_label: str | None = None
    state: str = "COMPLETE"
    created_at: str | None = None

    @classmethod
    def from_api(cls, data: dict) -> Track:
        genre = data.get("genre") or {}
        return cls(
            id=data["id"],
            display_title=data["displayTitle"],
            duration=data.get("duration", 0),
            genre_value=genre.get("value"),
            genre_label=genre.get("label"),
            state=data.get("state", "COMPLETE"),
            created_at=data.get("createdAt"),
        )


@dataclass
class SendResult:
    success: bool
    submission_id: str | None = None
    artist_name: str = ""
    error: str | None = None
    reason: str | None = None  # already_submitted, paused, private, genre_mismatch, etc.

    @classmethod
    def from_api(cls, data: dict, artist_name: str = "") -> SendResult:
        result_data = data.get("result", {}).get("data", {})
        return cls(
            success=bool(result_data.get("id")),
            submission_id=result_data.get("id"),
            artist_name=artist_name,
        )

    @classmethod
    def skipped(cls, artist_name: str, reason: str) -> SendResult:
        return cls(success=False, artist_name=artist_name, reason=reason)

    @classmethod
    def failed(cls, artist_name: str, error: str) -> SendResult:
        return cls(success=False, artist_name=artist_name, error=error)


@dataclass
class CanSendResult:
    can_send: bool
    reason: str = ""
    is_paused: bool = False
    is_private: bool = False
    paused_message: str | None = None

    @classmethod
    def from_api(cls, data: dict) -> CanSendResult:
        result_data = data.get("result", {}).get("data", {})
        inbox = result_data.get("inbox", {})
        return cls(
            can_send=result_data.get("canSend", False),
            reason=result_data.get("reason", ""),
            is_paused=inbox.get("isPaused", False),
            is_private=inbox.get("isPrivate", False),
            paused_message=inbox.get("pausedMessage"),
        )
