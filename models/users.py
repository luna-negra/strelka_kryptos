# import modules
from strelka.databases.models.rdbms.commons import (CreatedAtMixin,
                                                     IdxULIDMixin,
                                                     IsDeletedMixin)
from strelka.databases.models.rdbms.users import (BirthDateMixin,
                                                   EmailMixin,
                                                   FailedAccessMixin,
                                                   FirstNameMixin,
                                                   LastAccessAtMixin,
                                                   LastNameMixin,
                                                   NicknameMixin,
                                                   PasswordMixin,
                                                   PermissionMixin,
                                                   RoleMixin)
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
            FirstNameMixin,
            LastNameMixin,
            NicknameMixin,
            BirthDateMixin,
            RoleMixin,
            PermissionMixin,
            FailedAccessMixin,
            LastAccessAtMixin,
            CreatedAtMixin,
            IsDeletedMixin,
            SQLAlchemyBase):
    __tablename__ = "users"
    __db_alias__ = ["storage"]
    __init_rows__ = []
