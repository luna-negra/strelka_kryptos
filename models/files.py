# import modules
from strelka.databases.models.rdbms import (
    BigInteger,
    Boolean,
    DateTime,
    Mapped,
    String,
    mapped_column,
)
from strelka.databases.models.rdbms.commons import (
    CreatedAtMixin,
    IdxULIDMixin,
    IsDeletedMixin,
    UpdatedAtMixin,
)
from . import SQLAlchemyBase


class UploadedFiles(
    IdxULIDMixin,
    CreatedAtMixin,
    UpdatedAtMixin,
    IsDeletedMixin,
    SQLAlchemyBase,
):
    __tablename__ = "uploaded_files"
    __db_alias__ = ["storage"]
    __init_rows__ = []

    uploader_id: Mapped[String] = mapped_column(
        String(length=26),
        index=True,
        nullable=False,
    )
    category: Mapped[String] = mapped_column(
        String(length=32),
        index=True,
        nullable=False,
    )
    storage_backend: Mapped[String] = mapped_column(
        String(length=32),
        default="local",
        nullable=False,
    )
    storage_key: Mapped[String] = mapped_column(
        String(length=512),
        unique=True,
        nullable=False,
    )
    thumbnail_key: Mapped[String | None] = mapped_column(
        String(length=512),
        nullable=True,
    )
    original_name: Mapped[String] = mapped_column(
        String(length=255),
        nullable=False,
    )
    mime_type: Mapped[String] = mapped_column(
        String(length=128),
        nullable=False,
    )
    extension: Mapped[String] = mapped_column(
        String(length=32),
        nullable=False,
    )
    size_bytes: Mapped[BigInteger] = mapped_column(
        BigInteger(),
        nullable=False,
    )
    sha256: Mapped[String] = mapped_column(
        String(length=64),
        index=True,
        nullable=False,
    )
    visibility: Mapped[String] = mapped_column(
        String(length=32),
        default="private",
        index=True,
        nullable=False,
    )
    ref_type: Mapped[String | None] = mapped_column(
        String(length=64),
        index=True,
        nullable=True,
    )
    ref_id: Mapped[String | None] = mapped_column(
        String(length=64),
        index=True,
        nullable=True,
    )
    is_executable: Mapped[Boolean] = mapped_column(
        Boolean(),
        default=False,
        nullable=False,
    )


class FileAccessRequests(
    IdxULIDMixin,
    CreatedAtMixin,
    UpdatedAtMixin,
    SQLAlchemyBase,
):
    __tablename__ = "file_access_requests"
    __db_alias__ = ["storage"]
    __init_rows__ = []

    file_id: Mapped[String] = mapped_column(
        String(length=26),
        index=True,
        nullable=False,
    )
    requester_id: Mapped[String] = mapped_column(
        String(length=26),
        index=True,
        nullable=False,
    )
    permission: Mapped[String] = mapped_column(
        String(length=16),
        default="read",
        nullable=False,
    )
    status: Mapped[String] = mapped_column(
        String(length=16),
        default="pending",
        index=True,
        nullable=False,
    )
    request_note: Mapped[String] = mapped_column(
        String(length=500),
        default="",
        nullable=False,
    )
    reviewer_id: Mapped[String | None] = mapped_column(
        String(length=26),
        nullable=True,
    )
    review_note: Mapped[String] = mapped_column(
        String(length=500),
        default="",
        nullable=False,
    )
    reviewed_at: Mapped[DateTime | None] = mapped_column(
        DateTime(),
        nullable=True,
    )
