# import modules
from strelka.databases.models.rdbms import (
    Boolean,
    JSON,
    Mapped,
    String,
    mapped_column,
)
from strelka.databases.models.rdbms.commons import (
    CreatedAtMixin,
    IdxULIDMixin,
    UpdatedAtMixin,
)
from . import SQLAlchemyBase


class Roles(
    IdxULIDMixin,
    CreatedAtMixin,
    UpdatedAtMixin,
    SQLAlchemyBase,
):
    __tablename__ = "roles"
    __db_alias__ = ["storage"]
    __init_rows__ = []

    name: Mapped[String] = mapped_column(
        String(length=32),
        index=True,
        nullable=False,
        unique=True,
    )
    description: Mapped[String] = mapped_column(
        String(length=255),
        default="",
        nullable=False,
    )
    default_permissions: Mapped[JSON] = mapped_column(
        JSON(),
        default=list,
        nullable=False,
    )
    is_system: Mapped[Boolean] = mapped_column(
        Boolean(),
        default=False,
        nullable=False,
    )


class Permissions(
    IdxULIDMixin,
    CreatedAtMixin,
    UpdatedAtMixin,
    SQLAlchemyBase,
):
    __tablename__ = "permissions"
    __db_alias__ = ["storage"]
    __init_rows__ = []

    code: Mapped[String] = mapped_column(
        String(length=128),
        index=True,
        nullable=False,
        unique=True,
    )
    description: Mapped[String] = mapped_column(
        String(length=255),
        default="",
        nullable=False,
    )
    is_in_code: Mapped[Boolean] = mapped_column(
        Boolean(),
        default=True,
        nullable=False,
    )
    is_system: Mapped[Boolean] = mapped_column(
        Boolean(),
        default=False,
        nullable=False,
    )
