# import modules
from strelka.databases.models.rdbms.commons import (CreatedAtMixin,
                                                     IdxULIDMixin,
                                                     IsDeletedMixin)
from strelka.databases.models.rdbms.users import (EmailMixin,
                                                   FailedAccessMixin,
                                                   LastAccessAtMixin,
                                                   NicknameMixin,
                                                   PasswordMixin,
                                                   PermissionMixin,
                                                   RoleMixin,
                                                   TwoFactorMixin)
from . import (Annotated,
               Indexed,
               Field,
               MongoBase,
               PydanticObjectId,
               SQLAlchemyBase,
               ULID,
               UUID,
               date)


class Users(IdxULIDMixin,
            EmailMixin,
            PasswordMixin,
            NicknameMixin,
            RoleMixin,
            PermissionMixin,
            FailedAccessMixin,
            LastAccessAtMixin,
            TwoFactorMixin,
            CreatedAtMixin,
            IsDeletedMixin,
            SQLAlchemyBase):
    __tablename__ = "users"
    __db_alias__ = ["storage"]
    __init_rows__ = []
